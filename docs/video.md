# Video and webcam inspection

Both use the same PatchCore models, thresholds and heatmaps as photos. See [vision-model.md](vision-model.md).

## What it is, and what it is not
- **Recorded video** is checked after it was recorded. It is not a live factory feed.
- **Only sampled frames are checked**, every 0.5 to 5 seconds. A defect that shows only between two of them is missed. This is not continuous real-time monitoring.
- **The webcam is live**, but it is an ordinary camera. The models only know their 27 dataset products, seen from the dataset's angle and in its light. Anything else in view is flagged as unusual, which is expected.
- Times on screen are measured, never estimated.

## Recorded video
1. The server checks the file: MP4, MOV or WebM, up to 50 MB, 60 seconds and 4K.
2. A background worker takes one video at a time. For each chosen moment it decodes the frame, runs the model and saves the score straight away, so the page can show progress.
3. Heatmaps are stored for flagged frames only. An uploaded video is deleted after the check.
4. Flagged frames next to each other become one **event** with a start, an end and its highest score.
5. If an event meets the conditions you chose (lowest score, frames in a row), **one incident per video** is created, and the automation rules are applied to it. It lists the time of every such event.

If the app restarts halfway, the inspection is marked as failed with that reason.

## Replay videos
No free factory footage shows our 27 products, so `backend/make_videos.py` makes one video per product from public test images: 6 normal and 6 defective, 2 seconds each, picked at random before any result was seen. They are still images, not film. Their advantage is that the right answer is known, so the page shows how many verdicts were right. Results: [video-report.md](video-report.md).

They do not test motion blur, changing light or a moving camera.

## Webcam
The browser asks for permission, then sends one frame and waits for its answer before sending the next. A slow connection therefore lowers the pace instead of building up a delay. Frames are dropped after the check unless you press **Save this frame**. If permission is refused, the camera is unplugged, the server reports an error or the connection drops, sending stops and the page says why.

## Known limits
- One video is checked at a time, and three more can wait.
- The free server has about two processor cores, so it is slower than the times in the reports.
- The webcam was tested with a simulated camera. A real one still needs a check.
