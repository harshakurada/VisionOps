# Anomaly detection model

Measured results are in [model-report.md](model-report.md), which the fitting run generates. This page explains the method.

## Which model, and why

| | PatchCore (used live) | PaDiM (baseline) | AnomalyCLIP (studied, not run) |
| --- | --- | --- | --- |
| Paper | Roth et al., IEEE/CVF CVPR 2022. Our base paper | Defard et al., ICPR Workshops 2021 | Zhou et al., ICLR 2024 |
| Idea | Remember normal patches, measure the distance to the nearest | Describe normal patches at each position by a bell curve | Learn text prompts for "normal" and "damaged" on top of CLIP |
| Needs from our product | Normal images | Normal images | Nothing |
| Needs labelled defects | No | No | Yes, from another dataset |
| Network | WideResNet-50 | ResNet-18 | CLIP ViT-L/14 |
| Published image AUROC, MVTec AD | 99.0 (1% memory) | see paper | 91.5 |
| Published image AUROC, VisA | 94.6 (as reported in the AnomalyCLIP paper) | see paper | 82.1 |

The numbers in this table come from the papers, not from us.

We chose PatchCore because:

- We have normal images for every category, and using them is worth several points of accuracy.
- It never sees a defect while fitting, so it is not limited to known defect types.
- It fits in minutes without a GPU and answers on a CPU.

AnomalyCLIP is the better choice when a product has no normal images at all. It is the natural next step for products outside our 27 categories.

A language model never decides whether a part is defective anywhere in this system.

## Architecture

```
Photo -> resize to 256 x 256 -> WideResNet-50, frozen -> stage 2 (32 x 32 x 512) and stage 3 (16 x 16 x 1024)
      -> average each patch with its neighbours (3 x 3) -> join: 1,024 patches, 1,536 numbers each
      -> distance from each patch to its nearest remembered normal patch
      -> largest distance = image score     -> all distances, enlarged and blurred = pixel map
```

- **Fitting:** collect the patches of all training images, then keep 1% of them. Each kept patch is the one farthest from those already kept, so rare but normal details survive. Distances for this step use a random projection to 128 numbers.
- **Pretrained weights:** torchvision `Wide_ResNet50_2_Weights.IMAGENET1K_V1` and, for PaDiM, `ResNet18_Weights.IMAGENET1K_V1`. Both were trained on ImageNet. We never change them, so there is no training by gradient descent.
- **PaDiM:** stages 1 to 3, 100 randomly chosen channels, a mean and covariance for each of 64 x 64 positions, Mahalanobis distance.

### Differences from the base paper

- The whole picture is used at 256 x 256. The paper crops the centre to 224 x 224, which can cut off a defect at the edge.
- Only 80% of the official training images are used for fitting. The rest set the thresholds.
- The image score is the plain largest distance, without the paper's small re-weighting step.
- Stage features are joined directly instead of being pooled to 1,024 numbers.

So our results are our own measurements and need not equal the published ones.

## Dataset preprocessing

`visionops_data/preprocess.py` is used for fitting, evaluation and live photos alike: RGB, resize, ImageNet normalisation. Masks are resized with nearest-neighbour. See [datasets.md](datasets.md). Sideways phone photos are turned upright first.

## Thresholds

- **Image:** the 95th percentile of the scores of held-out normal images. About 1 normal image in 20 is expected to be flagged.
- **Pixel:** the 99.9th percentile of their pixel scores. It decides which regions are outlined.

Both rules were fixed before any test result was seen. Test images never influence them.

## Inference procedure

1. The API checks the login, file type, size and dimensions.
2. It finds the active model for the machine's product category.
3. The vision code, in the same app, runs the steps above on at most 2 CPU cores, one photo at a time.
4. The photo, heatmap, score, regions and audit entry are saved. The page shows the photo and map side by side.

During fitting, each saved model is loaded again by the same service code and must give the evaluated scores, so the website and the report cannot drift apart.

### Reading the result

- **Anomaly score:** the distance squeezed into 0 to 1 with the threshold at 0.50: `r^4 / (1 + r^4)`, where r is distance divided by threshold. It keeps the order, so it changes no metric and no decision.
- **Confidence:** PatchCore gives no probability, and we do not pretend otherwise. Instead the page shows the share of held-out normal images that looked less unusual, and the measured recall and precision of that category.
- **Heatmap colours** use a fixed scale per model. Normal photos stay dark instead of always showing a red spot.

## Metrics

- **Image AUROC and AP:** how well scores separate defective from normal images, at every threshold.
- **Precision, recall, F1:** at our threshold. `image_f1_best` is the best possible F1 on the test set, which many papers report. It looks at the answers, so we do not use it as our result.
- **Pixel AUROC and AP:** the same question for each pixel, at 256 x 256.
- **PRO:** average overlap with each separate defect, up to 30% false positive pixels. Small defects count as much as large ones.
- **Pixel F1:** overlap of the outlined regions with the ground truth.

## Limitations

- A model exists only for the 27 dataset categories. For any other product the result means nothing.
- The photo must look like the dataset's: same product, angle, distance, background and light. A phone photo of a real bottle will probably be flagged because the scene is new, not because the bottle is damaged.
- It finds what is unusual. It does not name the defect or its cause.
- At 256 x 256 the smallest VisA defects shrink to a pixel or two. Resolution is part of the planned ablation.
- Regions are blurry, because one patch covers 8 x 8 pixels. Outlines are usually larger than the defect.
- Precision depends on how common defects are. Both test sets hold far more defects than a real factory line, so precision there would be lower.
- Thresholds come from few images in some categories, such as 12 for toothbrush.
- One random seed was used.
- MVTec AD allows non-commercial use only, so models fitted on it do too.

## Run it again

The **Fit models** workflow runs on GitHub's own machines, which are free for public repositories. It splits the categories over 7 machines and publishes the fitted models as a GitHub release, with their fingerprints in `backend/release.json`. The website downloads each file when it is first needed and checks its fingerprint. After a new run is merged, an admin opens **Analytics and Research** and clicks **Load latest results**.

## Sources

- [PatchCore](https://arxiv.org/abs/2106.08265), [official code](https://github.com/amazon-science/patchcore-inspection)
- [PaDiM](https://arxiv.org/abs/2011.08785)
- [AnomalyCLIP](https://arxiv.org/abs/2310.18961), [official code](https://github.com/zqhang/AnomalyCLIP)
