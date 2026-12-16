# Datasets

| | MVTec AD | VisA |
| --- | --- | --- |
| Publisher | MVTec Software GmbH | Amazon |
| Contents | 5,354 images, 15 objects and textures | 10,821 images, 12 objects |
| Licence | CC BY-NC-SA 4.0: non-commercial use, credit, share alike | CC BY 4.0: credit |
| Source | [mvtec.com](https://www.mvtec.com/company/research/datasets/mvtec-ad) | [spot-diff on GitHub](https://github.com/amazon-science/spot-diff) |
| Labels | Folder names | `image_anno.csv` and the authors' one-class split file |

The measured numbers and quality checks are in [dataset-report.md](dataset-report.md), which the pipeline generates.

## Pipeline

```
Publisher or exact copy -> GitHub's machine: download -> check fingerprint -> unpack -> open every image and mask
          -> compare totals with the published ones -> split -> fit and evaluate -> previews + index + report
Admin clicks "Load records" -> index -> database table -> Datasets page
```

- Code: `backend/fit.py` and `backend/visionops_data/`. It runs in the **Fit models** workflow.
- If the fingerprint or the totals are wrong, the pipeline stops and saves nothing.
- The originals are never stored on a laptop, in the database or in this repository.
- The website shows reduced copies, at most 640 pixels wide or high, from this repository's releases. Each release names the authors and licence. MVTec AD copies stay under CC BY-NC-SA 4.0.
- Test images are also kept at the model's own 256 x 256 input size without loss, so checking one on the website gives the evaluated verdict.

## Splits

Train and test are the publishers' own. Validation is ours: 20% of each category's training images. Train and validation hold normal images only. The database refuses a defective image outside the test split.

## Metadata table

`dataset_images` has one row per image: dataset, category, path, filename, split, official split, label, defect type, mask path, defect area, width, height, file size, fingerprint and any problems found.

VisA images can show several defects. Their labels are kept exactly as published, including spelling.

## Preprocessing

`visionops_data/preprocess.py` is shared by training and live inspection.

- **Image:** RGB, whole picture resized to 256 x 256, then normalised with the ImageNet mean and spread.
- **Mask:** any value above zero is a defect. Resized with nearest-neighbour, so it stays strictly 0 or 1.

Resizing changes the proportions of images that are not square, which includes VisA.

## Samples

Each row shows a normal test image, a defective one, and the same one with the publisher's ground truth in red.

**MVTec AD**, resized and marked by us. CC BY-NC-SA 4.0, P. Bergmann et al., CVPR 2019. This sheet is shared under the same licence.

![MVTec AD samples](samples-mvtec_ad.jpg)

**VisA**, resized and marked by us. CC BY 4.0, Y. Zou et al., ECCV 2022.

![VisA samples](samples-visa.jpg)
