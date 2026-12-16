"""Facts about each dataset, taken from its publisher. Nothing here is estimated."""

DATASETS = {
    "mvtec_ad": {
        "name": "MVTec AD",
        "license": "CC BY-NC-SA 4.0",
        "license_url": "https://creativecommons.org/licenses/by-nc-sa/4.0/",
        "source_url": "https://www.mvtec.com/company/research/datasets/mvtec-ad",
        "citation": "P. Bergmann, M. Fauser, D. Sattlegger, C. Steger. MVTec AD: A Comprehensive Real-World "
                    "Dataset for Unsupervised Anomaly Detection. CVPR, 2019.",
        "archive_url": "https://mvtec-datasets.com/datasets/mvtec_anomaly_detection/mvtec_anomaly_detection.tar.xz",
        # An exact public copy, for when the publisher refuses cloud machines. Same fingerprint check
        "mirror_url": "https://huggingface.co/datasets/micguida1/mvtech_anomaly_detection/resolve/main/"
                      "mvtec_anomaly_detection.tar.xz",
        "archive_sha256": "cf4313b13603bec67abb49ca959488f7eedce2a9f7795ec54446c649ac98cd3d",
        "categories": ["bottle", "cable", "capsule", "carpet", "grid", "hazelnut", "leather", "metal_nut", "pill",
                       "screw", "tile", "toothbrush", "transistor", "wood", "zipper"],
        # Published totals: official training images, official test images
        "expected": {"train": 3629, "test": 1725},
    },
    "visa": {
        "name": "VisA",
        "license": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "source_url": "https://github.com/amazon-science/spot-diff",
        "citation": "Y. Zou, J. Jeong, L. Pemula, D. Zhang, O. Dabeer. SPot-the-Difference Self-Supervised "
                    "Pre-training for Anomaly Detection and Segmentation. ECCV, 2022.",
        "archive_url": "https://amazon-visual-anomaly.s3.us-west-2.amazonaws.com/VisA_20220922.tar",
        "archive_sha256": "2eb8690c803ab37de0324772964100169ec8ba1fa3f7e94291c9ca673f40f362",
        "categories": ["candle", "capsules", "cashew", "chewinggum", "fryum", "macaroni1", "macaroni2", "pcb1",
                       "pcb2", "pcb3", "pcb4", "pipe_fryum"],
        "expected": {"train": 8659, "test": 2162},
        # The authors' one-class split, pinned to one commit
        "split_url": "https://raw.githubusercontent.com/amazon-science/spot-diff/"
                     "2a692ab575001cbde74d402d897a7286086c6199/split_csv/1cls.csv",
        "split_sha256": "a48557e6033318cb90556f706196bc9d247a776a23ea51aecee5a80dd0332995",
    },
}
