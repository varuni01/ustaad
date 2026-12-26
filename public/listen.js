const CLIPS = 8;
const $ = (id) => document.getElementById(id);
const answers = [];
let audio, changedAt;

function load() {
  changedAt = null;
  audio = new Audio(`listen/${answers.length + 1}.wav`);
  $("step").textContent = `Clip ${answers.length + 1} of ${CLIPS}`;
  $("answers").hidden = true;
  $("answers").reset();
  $("state").textContent = "";
  $("play").disabled = false;
  $("changed").disabled = true;
  audio.onended = () => {
    $("changed").disabled = true;
    $("play").disabled = false;
    $("play").textContent = "Hear it again";
    $("answers").hidden = false;
  };
  audio.onerror = () => {
    $("state").textContent = "This clip did not load. Check your connection and refresh the page.";
  };
  $("play").textContent = "Play";
}

$("play").onclick = () => {
  // Only the first listen is timed: on a second one people know what is coming.
  const first = $("answers").hidden;
  audio.currentTime = 0;
  audio.play().then(() => {
    $("play").disabled = true;
    $("changed").disabled = !first;
  }).catch(() => ($("state").textContent = "This clip could not be played. Please try again."));
};

$("changed").onclick = () => {
  changedAt = audio.currentTime;
  $("changed").disabled = true;
  $("state").textContent = "Noted. Keep listening to the end.";
};

$("answers").onsubmit = (event) => {
  event.preventDefault();
  audio.pause();
  const form = new FormData(event.target);
  answers.push(`${answers.length + 1}:${form.get("start")}${form.get("end")}${changedAt === null ? "-" : changedAt.toFixed(1)}`);
  if (answers.length < CLIPS) return load();
  $("step").textContent = "All done";
  for (const id of ["play", "changed", "answers"]) $(id).hidden = true;
  $("step").nextElementSibling.hidden = true;
  $("state").textContent = "";
  $("code").value = `U1 ${answers.join(" ")}`;
  $("done").hidden = false;
};

$("copy").onclick = async () => {
  $("code").select();
  try {
    await navigator.clipboard.writeText($("code").value);
    $("copied").textContent = "Copied.";
  } catch {
    $("copied").textContent = "Press Ctrl+C to copy, or hold the text on a phone.";
  }
};

load();
