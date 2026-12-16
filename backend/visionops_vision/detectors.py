"""PatchCore (Roth et al., CVPR 2022) and PaDiM (Defard et al., 2021).

Both compare pretrained CNN features of an image's patches with those of normal images.
Nothing is trained by gradient descent, and neither ever sees a defect while fitting.
"""
import numpy as np
import torch
import torch.nn.functional as F
from scipy.ndimage import gaussian_filter

SMOOTHING = 4  # Gaussian blur of the pixel map, as in both papers
BATCH = 8


class Backbone(torch.nn.Module):
    """A frozen ImageNet network that returns the outputs of chosen stages."""

    def __init__(self, name: str, stages: tuple[int, ...], weights: str | None = "IMAGENET1K_V1"):
        super().__init__()
        import torchvision

        net = getattr(torchvision.models, name)(weights=weights)
        self.stem = torch.nn.Sequential(net.conv1, net.bn1, net.relu, net.maxpool)
        self.blocks = torch.nn.ModuleList(getattr(net, f"layer{i}") for i in range(1, max(stages) + 1))
        self.stages = stages
        self.eval().requires_grad_(False)

    def forward(self, images: torch.Tensor) -> list[torch.Tensor]:
        found, x = [], self.stem(images)
        for number, block in enumerate(self.blocks, 1):
            x = block(x)
            if number in self.stages:
                found.append(x)
        return found


def join(maps: list[torch.Tensor]) -> torch.Tensor:
    """Stack feature maps at the size of the first one. Result: image, channel, row, column."""
    size = maps[0].shape[-2:]
    return torch.cat([m if m.shape[-2:] == size else F.interpolate(m, size, mode="bilinear", align_corners=False)
                      for m in maps], dim=1)


def pixel_map(patches: torch.Tensor, size: int) -> np.ndarray:
    """Enlarge a grid of patch scores to the input size and smooth it."""
    large = F.interpolate(patches[None, None], (size, size), mode="bilinear", align_corners=False)[0, 0]
    return gaussian_filter(large.numpy(), SMOOTHING)


def greedy_coreset(features: torch.Tensor, count: int, seed: int, projection: int = 128) -> torch.Tensor:
    """Indices of patches that cover the feature space: keep adding the one farthest from those chosen.

    Distances are measured after a random projection, which the paper uses to save time.
    """
    random = torch.Generator().manual_seed(seed)
    matrix = torch.randn(features.shape[1], projection, generator=random) / projection ** 0.5
    points = features @ matrix
    norms = (points ** 2).sum(1)
    chosen = [int(torch.randint(len(points), (1,), generator=random))]
    nearest = torch.full((len(points),), float("inf"))
    while len(chosen) < count:
        last = chosen[-1]
        nearest = torch.minimum(nearest, norms + norms[last] - 2 * (points @ points[last]))
        nearest[last] = -float("inf")  # never choose the same patch twice
        chosen.append(int(nearest.argmax()))
    return torch.tensor(chosen)


class PatchCore:
    """Keeps a small memory of normal patches. A patch far from all of them is unusual."""

    name = "PatchCore"
    config = {"backbone": "wide_resnet50_2", "stages": [2, 3], "coreset": 0.01, "projection": 128,
              "neighbours": 1, "smoothing": SMOOTHING}

    def __init__(self, backbone=None, memory: torch.Tensor | None = None):
        self.backbone = backbone or Backbone(self.config["backbone"], tuple(self.config["stages"]))
        self.memory = memory

    @torch.inference_mode()
    def features(self, images: np.ndarray) -> torch.Tensor:
        """Average each patch with its 3 x 3 neighbours, then join both stages."""
        maps = self.backbone(torch.from_numpy(images))
        return join([F.avg_pool2d(m, 3, stride=1, padding=1) for m in maps])

    @torch.inference_mode()
    def fit(self, images: np.ndarray, seed: int = 0) -> None:
        parts = [self.features(images[i:i + BATCH]).movedim(1, -1).flatten(0, 2) for i in range(0, len(images), BATCH)]
        patches = torch.cat(parts)
        keep = greedy_coreset(patches, max(1, round(len(patches) * self.config["coreset"])), seed,
                              self.config["projection"])
        # Half precision is what gets saved, so evaluation uses exactly what is served
        self.memory = patches[keep].half().float()

    @torch.inference_mode()
    def predict(self, image: np.ndarray) -> tuple[float, np.ndarray]:
        """Image score (its most unusual patch) and a score for every pixel."""
        found = self.features(image[None])[0]
        rows, columns = found.shape[-2:]
        distances = torch.cdist(found.flatten(1).T.contiguous(), self.memory).min(dim=1).values
        return float(distances.max()), pixel_map(distances.reshape(rows, columns), image.shape[-1])


class PaDiM:
    """Models normal features at each position as a bell curve and measures the distance from it."""

    name = "PaDiM"
    config = {"backbone": "resnet18", "stages": [1, 2, 3], "features": 100, "regularisation": 0.01,
              "smoothing": SMOOTHING}

    def __init__(self, backbone=None):
        self.backbone = backbone or Backbone(self.config["backbone"], tuple(self.config["stages"]))
        self.channels = self.mean = self.inverse = None

    @torch.inference_mode()
    def features(self, images: np.ndarray) -> torch.Tensor:
        """Result: image, position, chosen channel."""
        found = join(self.backbone(torch.from_numpy(images)))
        if self.channels is None:
            random = torch.Generator().manual_seed(self._seed)
            self.channels = torch.randperm(found.shape[1], generator=random)[:self.config["features"]]
        return found[:, self.channels].flatten(2).movedim(1, -1)

    @torch.inference_mode()
    def fit(self, images: np.ndarray, seed: int = 0) -> None:
        self._seed, self.channels = seed, None
        found = torch.cat([self.features(images[i:i + BATCH]) for i in range(0, len(images), BATCH)])
        self.mean = found.mean(0)
        size = found.shape[-1]
        self.inverse = torch.empty(found.shape[1], size, size)
        for start in range(0, found.shape[1], 256):  # a few positions at a time, to save memory
            part = (found[:, start:start + 256] - self.mean[start:start + 256]).movedim(0, 1)
            spread = part.mT @ part / max(1, len(found) - 1) + self.config["regularisation"] * torch.eye(size)
            self.inverse[start:start + 256] = torch.linalg.inv(spread)

    @torch.inference_mode()
    def predict(self, image: np.ndarray) -> tuple[float, np.ndarray]:
        away = self.features(image[None])[0] - self.mean
        distances = torch.einsum("pi,pij,pj->p", away, self.inverse, away).clamp(min=0).sqrt()
        side = round(len(distances) ** 0.5)
        scores = pixel_map(distances.reshape(side, side), image.shape[-1])
        return float(scores.max()), scores
