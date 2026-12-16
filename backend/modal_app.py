"""Runs the API and the vision service on Modal. Deployed by GitHub Actions from the backend folder."""
import modal

from visionops_vision.cloud import image as vision_image

api_image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install_from_requirements("requirements.txt")
    .add_local_python_source("visionops_api", "visionops_data", "visionops_vision")
)
app = modal.App("visionops")
datasets = modal.Volume.from_name("visionops-datasets", create_if_missing=True)  # filled by data_app.py
models = modal.Volume.from_name("visionops-models", create_if_missing=True)  # filled from the Fit models workflow
files = modal.Volume.from_name("visionops-files", create_if_missing=True)  # inspected photos and heatmaps


@app.cls(
    image=vision_image,
    volumes={"/models": models.with_mount_options(read_only=True)},
    cpu=4, memory=4096,
    max_containers=2,
    scaledown_window=300,
    timeout=120,
)
class Vision:
    """Separate from the API, so pages load quickly without PyTorch."""

    @modal.enter()
    def start(self):
        import torch

        from visionops_vision.service import Inspector

        torch.set_num_threads(4)
        self.inspector = Inspector("/models", refresh=models.reload)

    @modal.method()
    def inspect(self, content: bytes, weights_path: str) -> dict:
        return self.inspector.inspect(content, weights_path)


@app.function(
    image=api_image,
    secrets=[modal.Secret.from_name("visionops", required_keys=["SUPABASE_URL", "SUPABASE_SECRET_KEY"])],
    volumes={"/data": datasets.with_mount_options(read_only=True),
             "/models": models.with_mount_options(read_only=True), "/files": files},
    max_containers=2,  # caps the cost if the API is flooded
    scaledown_window=300,
    timeout=150,
)
@modal.concurrent(max_inputs=40)
@modal.asgi_app(label="visionops-api")
def api():
    from visionops_api.files import FileStore
    from visionops_api.main import create_app
    from visionops_data.store import DatasetStore

    return create_app(
        datasets=DatasetStore("/data", refresh=datasets.reload),
        dataset_files=FileStore("/data", refresh=datasets.reload),
        model_files=FileStore("/models", refresh=models.reload),
        files=FileStore("/files", refresh=files.reload, commit=files.commit),
        inspector=lambda content, weights_path: Vision().inspect.remote(content, weights_path),
    )
