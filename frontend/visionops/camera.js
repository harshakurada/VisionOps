// Live camera: shows the video, sends one frame at a time, and waits for its answer before sending the next.
const ERRORS = {
  NotAllowedError: "Camera permission was refused. Click the icon beside the web address, allow the camera, then press Start again.",
  NotFoundError: "No camera was found. Connect one, then press Start again.",
  OverconstrainedError: "No suitable camera was found.",
  NotReadableError: "The camera is busy. Close other apps that use it, then press Start again.",
};
const ANSWER_LIMIT_MS = 90000; // the first check also loads the model
const LONGEST_SIDE = 960;

function create(root) {
  const find = (name) => root.querySelector(`[data-part="${name}"]`);
  const video = find("video"), status = find("status"), facts = find("facts");
  const buttons = { start: find("start"), pause: find("pause"), stop: find("stop") };
  const me = { state: "off", stream: null, waiting: null, timer: null, data: {}, send: null, count: 0, attempt: 0 };

  const say = (text, problem = false) => {
    status.textContent = text;
    status.classList.toggle("problem", problem);
  };

  const draw = () => {
    buttons.start.textContent = me.state === "paused" ? "Resume" : "Start";
    buttons.start.disabled = !me.data.ready || me.state === "live" || me.state === "asking";
    buttons.pause.disabled = me.state !== "live";
    buttons.stop.disabled = me.state === "off";
    root.querySelector(".frame").dataset.state = me.state;
  };

  const clear = () => { clearTimeout(me.timer); me.timer = null; me.waiting = null; };

  const pause = (text, problem) => {
    clear();
    me.state = "paused";
    video.pause();
    say(text, problem);
    draw();
  };

  const stop = (text = "Camera is off.", problem = false) => {
    clear();
    me.attempt += 1; // ignore a permission answer that arrives after Stop
    if (me.stream) me.stream.getTracks().forEach((track) => { track.onended = null; track.stop(); });
    me.stream = video.srcObject = null;
    me.state = "off";
    facts.textContent = "";
    say(text, problem);
    draw();
  };

  const capture = () => {
    if (me.state !== "live" || me.waiting) return;
    if (!me.data.ready) return pause("Choose a machine first.", true);
    if (!video.videoWidth) { me.timer = setTimeout(capture, 200); return; }
    const scale = Math.min(1, LONGEST_SIDE / Math.max(video.videoWidth, video.videoHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    me.count += 1;
    me.waiting = { id: `${Date.now()}-${me.count}`, sent: performance.now() };
    say("Live. Checking a frame...");
    me.timer = setTimeout(() => pause("No answer from the server. Check your connection, then press Resume.", true),
      ANSWER_LIMIT_MS);
    me.send("frame", { id: me.waiting.id, asset: me.data.asset, image: canvas.toDataURL("image/jpeg", 0.92) });
  };

  const answered = (reply) => {
    if (!reply || !me.waiting || reply.id !== me.waiting.id) return;
    const took = performance.now() - me.waiting.sent;
    clear();
    if (reply.error) return pause(`${reply.error} Press Resume to try again.`, true);
    facts.textContent = `Last frame: ${(took / 1000).toFixed(1)} s from sending it to getting the result`;
    say("Live. Waiting for the next frame.");
    me.timer = setTimeout(capture, Math.max(0, me.data.every_ms - took));
  };

  const start = async () => {
    if (me.state === "paused" && me.stream) {
      me.state = "live";
      draw();
      await video.play().catch(() => {});
      return capture();
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      return stop("This browser does not allow camera access here. Open the app over https in a current browser.", true);
    }
    const attempt = (me.attempt += 1);
    me.state = "asking";
    say("Allow the camera when your browser asks.");
    draw();
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: false, video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 } },
      });
    } catch (error) {
      if (attempt === me.attempt) stop(ERRORS[error.name] || "The camera could not be started. Try again.", true);
      return;
    }
    if (attempt !== me.attempt) return stream.getTracks().forEach((track) => track.stop());
    me.stream = video.srcObject = stream;
    stream.getVideoTracks()[0].onended = () => stop("The camera was disconnected.", true);
    me.state = "live";
    draw();
    await video.play().catch(() => {});
    capture();
  };

  const offline = () => { if (me.state === "live") pause("You are offline. Reconnect, then press Resume.", true); };
  window.addEventListener("offline", offline);
  buttons.start.onclick = start;
  buttons.pause.onclick = () => pause("Paused. No frames are being sent.");
  buttons.stop.onclick = () => stop();
  say("Camera is off.");

  me.update = (data, send) => {
    me.data = data;
    me.send = send;
    draw();
    answered(data.reply);
  };
  me.remove = () => { window.removeEventListener("offline", offline); stop(); };
  return me;
}

const cameras = new WeakMap();

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  if (!cameras.has(parentElement)) cameras.set(parentElement, create(parentElement));
  const camera = cameras.get(parentElement);
  camera.update(data, setTriggerValue);
  return () => { camera.remove(); cameras.delete(parentElement); };
}
