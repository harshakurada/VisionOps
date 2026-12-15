"""Runs the API on Modal. Deployed by GitHub Actions from the backend folder."""
import modal

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install_from_requirements("requirements.txt")
    .add_local_python_source("visionops_api")
)
app = modal.App("visionops")


@app.function(
    image=image,
    secrets=[modal.Secret.from_name("visionops", required_keys=["SUPABASE_URL", "SUPABASE_SECRET_KEY"])],
    max_containers=2,  # caps the cost if the API is flooded
    scaledown_window=300,
    timeout=150,
)
@modal.concurrent(max_inputs=40)
@modal.asgi_app(label="visionops-api")
def api():
    from visionops_api.main import create_app

    return create_app()
