"""The Modal image shared by fitting and live inspection, so both run identical library versions."""
import modal

BACKBONES = ("wide_resnet50_2", "resnet18")
PRETRAINED = "; ".join(["import torchvision.models as m", *(f"m.{name}(weights='IMAGENET1K_V1')" for name in BACKBONES)])

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("torch==2.14.1+cpu", "torchvision==0.29.1+cpu", extra_index_url="https://download.pytorch.org/whl/cpu")
    .pip_install("numpy==2.5.2", "pillow==12.3.0", "scipy==1.18.1", "scikit-learn==1.10.0")
    .run_commands(f'python -c "{PRETRAINED}"')  # stored in the image, so a cold start downloads nothing
    .add_local_python_source("visionops_data", "visionops_vision")
)
