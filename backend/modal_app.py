"""Runs the API on Modal. Deployed by GitHub Actions from the backend folder."""
import modal

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install_from_requirements("requirements.txt")
    .add_local_python_source("visionops_api", "visionops_data")
)
app = modal.App("visionops")
datasets = modal.Volume.from_name("visionops-datasets", create_if_missing=True)  # filled by data_app.py


@app.function(
    image=image,
    secrets=[modal.Secret.from_name("visionops", required_keys=["SUPABASE_URL", "SUPABASE_SECRET_KEY"])],
    volumes={"/data": datasets.with_mount_options(read_only=True)},
    max_containers=2,  # caps the cost if the API is flooded
    scaledown_window=300,
    timeout=150,
)
@modal.concurrent(max_inputs=40)
@modal.asgi_app(label="visionops-api")
def api():
    from visionops_api.main import create_app
    from visionops_data.store import DatasetStore

    return create_app(datasets=DatasetStore("/data", refresh=datasets.reload))
