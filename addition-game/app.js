/* global window, document */

const STORAGE_KEY = "addition-quest:v1";

function clampInt(value, min, max, fallback) {
  const n = Number.parseInt(String(value ?? ""), 10);
  if (!Number.isFinite(n)) return fallback;
  return Math.max(min, Math.min(max, n));
}

function pickMaxNumber(difficulty, customMax) {
  if (difficulty === "easy") return 10;
  if (difficulty === "medium") return 20;
  if (difficulty === "hard") return 50;
  return clampInt(customMax, 5, 500, 20);
}

function loadSettings() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

function saveSettings(settings) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
  } catch {
    // ignore storage errors
  }
}

function makeRng() {
  // Light deterministic-ish randomness isn't needed; keep it simple.
  return () => Math.random();
}

function makeBeep() {
  let audioContext = null;
  let unlocked = false;

  function ensure() {
    if (!audioContext) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return null;
      audioContext = new Ctx();
    }
    return audioContext;
  }

  async function unlock() {
    const ctx = ensure();
    if (!ctx || unlocked) return;
    try {
      // Some browsers need a user gesture to start audio.
      if (ctx.state === "suspended") await ctx.resume();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      gain.gain.value = 0.0001;
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.01);
      unlocked = true;
    } catch {
      // ignore
    }
  }

  function play({ type = "sine", freq = 440, dur = 0.08, vol = 0.05 } = {}) {
    const ctx = ensure();
    if (!ctx) return;
    const t0 = ctx.currentTime;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.value = freq;
    gain.gain.value = 0.0001;
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(t0);
    gain.gain.setValueAtTime(0.0001, t0);
    gain.gain.exponentialRampToValueAtTime(Math.max(0.0001, vol), t0 + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
    osc.stop(t0 + dur + 0.02);
  }

  function correct() {
    play({ type: "triangle", freq: 660, dur: 0.07, vol: 0.06 });
    play({ type: "triangle", freq: 880, dur: 0.09, vol: 0.05 });
  }

  function wrong() {
    play({ type: "sawtooth", freq: 180, dur: 0.12, vol: 0.045 });
  }

  function click() {
    play({ type: "square", freq: 520, dur: 0.03, vol: 0.02 });
  }

  return { unlock, correct, wrong, click };
}

function fitCanvasToDisplay(canvas) {
  const dpr = Math.max(1, Math.min(2, window.devicePixelRatio || 1));
  const rect = canvas.getBoundingClientRect();
  const w = Math.max(1, Math.floor(rect.width * dpr));
  const h = Math.max(1, Math.floor(rect.height * dpr));
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  return { w, h, dpr };
}

function makeConfetti(canvas) {
  const ctx = canvas.getContext("2d", { alpha: true });
  const pieces = [];
  let raf = null;
  let until = 0;

  const palette = ["#06b6d4", "#34d399", "#f59e0b", "#fb7185", "#60a5fa", "#a78bfa"];

  function spawn(count = 90) {
    const { w, h } = fitCanvasToDisplay(canvas);
    for (let i = 0; i < count; i++) {
      pieces.push({
        x: Math.random() * w,
        y: -20 - Math.random() * h * 0.2,
        vx: (Math.random() - 0.5) * 2.0,
        vy: 2.0 + Math.random() * 4.2,
        r: 3 + Math.random() * 6,
        rot: Math.random() * Math.PI,
        vr: (Math.random() - 0.5) * 0.15,
        color: palette[(Math.random() * palette.length) | 0],
        shape: Math.random() < 0.5 ? "rect" : "circle",
      });
    }
    until = performance.now() + 1400;
    canvas.classList.add("on");
    if (!raf) raf = requestAnimationFrame(tick);
  }

  function tick(now) {
    const { w, h } = fitCanvasToDisplay(canvas);
    ctx.clearRect(0, 0, w, h);
    const gravity = 0.07;

    for (let i = pieces.length - 1; i >= 0; i--) {
      const p = pieces[i];
      p.vy += gravity;
      p.x += p.vx;
      p.y += p.vy;
      p.rot += p.vr;

      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(p.rot);
      ctx.fillStyle = p.color;
      if (p.shape === "rect") ctx.fillRect(-p.r, -p.r, p.r * 2, p.r * 2 * 0.7);
      else {
        ctx.beginPath();
        ctx.arc(0, 0, p.r, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();

      const offscreen = p.y > h + 40 || p.x < -60 || p.x > w + 60;
      if (offscreen) pieces.splice(i, 1);
    }

    const running = now < until || pieces.length > 0;
    if (running) {
      raf = requestAnimationFrame(tick);
    } else {
      raf = null;
      canvas.classList.remove("on");
    }
  }

  function stop() {
    pieces.length = 0;
    until = 0;
    if (raf) cancelAnimationFrame(raf);
    raf = null;
    canvas.classList.remove("on");
    const { w, h } = fitCanvasToDisplay(canvas);
    ctx.clearRect(0, 0, w, h);
  }

  return { spawn, stop };
}

function main() {
  const rng = makeRng();

  const elA = document.getElementById("a");
  const elB = document.getElementById("b");
  const elScore = document.getElementById("score");
  const elStreak = document.getElementById("streak");
  const elBest = document.getElementById("best");
  const elHint = document.getElementById("hint");
  const elSlot = document.getElementById("answerSlot");
  const answerInput = document.getElementById("answerInput");
  const btnCheck = document.getElementById("btnCheck");
  const btnNext = document.getElementById("btnNext");
  const btnReset = document.getElementById("btnReset");
  const btnSettings = document.getElementById("btnSettings");
  const dialog = document.getElementById("settingsDialog");
  const timerPill = document.getElementById("timerPill");
  const elTimeLeft = document.getElementById("timeLeft");
  const microTip = document.getElementById("microTip");

  const starEls = [
    document.getElementById("star1"),
    document.getElementById("star2"),
    document.getElementById("star3"),
  ];

  const setDifficulty = document.getElementById("difficulty");
  const maxNumber = document.getElementById("maxNumber");
  const mode = document.getElementById("mode");
  const timerSeconds = document.getElementById("timerSeconds");
  const sound = document.getElementById("sound");
  const celebrate = document.getElementById("celebrate");
  const autoNext = document.getElementById("autoNext");
  const btnSaveSettings = document.getElementById("btnSaveSettings");
  const dialogForm = dialog.querySelector("form");

  const beeps = makeBeep();
  const confetti = makeConfetti(document.getElementById("confetti"));

  const defaults = {
    difficulty: "easy",
    customMax: 20,
    mode: "practice",
    timerSeconds: 60,
    sound: true,
    celebrate: true,
    autoNext: true,
  };

  const stored = loadSettings();
  const settings = { ...defaults, ...(stored || {}) };

  let score = 0;
  let streak = 0;
  let best = 0;
  let current = { a: 0, b: 0, sum: 0 };
  let locked = false;
  let attempts = 0;

  let timerId = null;
  let timeLeft = 0;
  let roundActive = false;
  let autoNextId = null;
  const dialogSupported = typeof dialog.showModal === "function";

  if (!dialogSupported) dialog.classList.add("fallback");

  function closeSettings() {
    if (dialogSupported) {
      try {
        dialog.close();
      } catch {
        // ignore
      }
      return;
    }
    dialog.removeAttribute("open");
  }

  function updateStars() {
    const s = Math.min(3, Math.floor(streak / 3));
    for (let i = 0; i < starEls.length; i++) {
      starEls[i].classList.toggle("on", i < s);
    }
  }

  function setHint(text, kind = "neutral") {
    elHint.textContent = text;
    const map = {
      neutral: "rgba(17, 24, 39, 0.7)",
      good: "rgba(5, 150, 105, 0.95)",
      bad: "rgba(225, 29, 72, 0.92)",
    };
    elHint.style.color = map[kind] || map.neutral;
  }

  function render() {
    elA.textContent = String(current.a);
    elB.textContent = String(current.b);
    elScore.textContent = String(score);
    elStreak.textContent = String(streak);
    elBest.textContent = String(best);
    elSlot.textContent = answerInput.value.trim() === "" ? "?" : answerInput.value.trim();
    updateStars();
    timerPill.style.display = settings.mode === "timed" ? "" : "none";
    if (settings.mode !== "timed") {
      elTimeLeft.textContent = "-";
      timerPill.classList.remove("urgent");
    }
  }

  function pickNumbers() {
    const max = pickMaxNumber(settings.difficulty, settings.customMax);
    const a = Math.floor(rng() * (max + 1));
    const b = Math.floor(rng() * (max + 1));
    return { a, b, sum: a + b };
  }

  function nextProblem({ keepInput = false } = {}) {
    if (autoNextId) {
      window.clearTimeout(autoNextId);
      autoNextId = null;
    }
    locked = false;
    attempts = 0;
    current = pickNumbers();
    if (!keepInput) answerInput.value = "";
    setHint(settings.mode === "timed" && !roundActive ? "Press Next to start the timer!" : "Solve it!");
    render();
    answerInput.focus();
  }

  function normalizeAnswer(text) {
    const cleaned = String(text ?? "").replace(/[^\d]/g, "");
    if (cleaned === "") return null;
    const n = Number.parseInt(cleaned, 10);
    if (!Number.isFinite(n)) return null;
    return n;
  }

  function setRoundActive(active) {
    roundActive = active;
    if (!active) {
      if (timerId) window.clearInterval(timerId);
      timerId = null;
      timeLeft = 0;
      timerPill.classList.remove("urgent");
      elTimeLeft.textContent = "-";
      microTip.textContent = "Tip: Use the keypad for big-button mode.";
      return;
    }

    timeLeft = clampInt(settings.timerSeconds, 10, 600, 60);
    elTimeLeft.textContent = `${timeLeft}s`;
    microTip.textContent = "Timed mode: Keep going until time ends!";
    timerId = window.setInterval(() => {
      timeLeft = Math.max(0, timeLeft - 1);
      elTimeLeft.textContent = `${timeLeft}s`;
      timerPill.classList.toggle("urgent", timeLeft > 0 && timeLeft <= 10);
      if (timeLeft <= 0) {
        setRoundActive(false);
        locked = true;
        setHint(`Time! Final score: ${score}. Press Reset or start again.`, "neutral");
        if (settings.sound) beeps.wrong();
      }
    }, 1000);
  }

  function maybeStartTimer() {
    if (settings.mode !== "timed") return;
    if (roundActive) return;
    setRoundActive(true);
  }

  function celebrateStreak() {
    if (!settings.celebrate) return;
    if (streak > 0 && streak % 5 === 0) confetti.spawn(110);
  }

  function checkAnswer() {
    if (locked) return;
    if (settings.mode === "timed" && !roundActive) maybeStartTimer();
    if (settings.mode === "timed" && !roundActive) return;
    if (settings.mode === "timed" && timeLeft <= 0) return;

    const n = normalizeAnswer(answerInput.value);
    if (n === null) {
      setHint("Type a number first.", "neutral");
      return;
    }

    const ok = n === current.sum;

    if (ok) {
      if (attempts === 0) {
        score += 10 + Math.min(20, streak * 2);
        streak += 1;
        best = Math.max(best, streak);
        setHint("Correct! Nice job.", "good");
        celebrateStreak();
      } else {
        // Encourage first-try accuracy: points are smaller after retries, and streak doesn't grow.
        score += 4;
        streak = 0;
        setHint(`Correct! ${current.a} + ${current.b} = ${current.sum}.`, "good");
      }
      if (settings.sound) beeps.correct();
      locked = true;

      if (settings.autoNext) {
        autoNextId = window.setTimeout(() => {
          autoNextId = null;
          if (settings.mode === "timed" && timeLeft <= 0) return;
          if (!locked) return;
          nextProblem({ keepInput: false });
        }, 650);
      }
    } else {
      attempts += 1;
      streak = 0;
      if (settings.sound) beeps.wrong();

      if (attempts < 2) {
        setHint("Not quite. Try again!", "bad");
        locked = false;
      } else {
        setHint(`Good try. ${current.a} + ${current.b} = ${current.sum}. Press Next.`, "neutral");
        locked = true;
      }
    }

    updateStars();
    render();
  }

  function resetScore() {
    score = 0;
    streak = 0;
    best = 0;
    locked = false;
    if (autoNextId) {
      window.clearTimeout(autoNextId);
      autoNextId = null;
    }
    confetti.stop();
    setRoundActive(false);
    nextProblem({ keepInput: false });
    setHint("Fresh start. You've got this!", "neutral");
  }

  function openSettings() {
    setDifficulty.value = settings.difficulty;
    maxNumber.value = String(clampInt(settings.customMax, 5, 500, 20));
    mode.value = settings.mode;
    timerSeconds.value = String(clampInt(settings.timerSeconds, 10, 600, 60));
    sound.checked = !!settings.sound;
    celebrate.checked = !!settings.celebrate;
    autoNext.checked = !!settings.autoNext;

    if (dialogSupported) {
      dialog.showModal();
    } else {
      dialog.setAttribute("open", "");
    }
  }

  function saveSettingsFromDialog() {
    settings.difficulty = String(setDifficulty.value);
    settings.customMax = clampInt(maxNumber.value, 5, 500, 20);
    settings.mode = String(mode.value);
    settings.timerSeconds = clampInt(timerSeconds.value, 10, 600, 60);
    settings.sound = !!sound.checked;
    settings.celebrate = !!celebrate.checked;
    settings.autoNext = !!autoNext.checked;
    saveSettings(settings);

    // Mode change affects timer state.
    setRoundActive(false);
    locked = false;
    nextProblem({ keepInput: false });
    render();

    setHint("Settings saved.", "neutral");
    closeSettings();
  }

  function onKeypad(key) {
    if (settings.sound) beeps.click();
    beeps.unlock();

    if (key === "enter") {
      checkAnswer();
      return;
    }
    if (key === "clear") {
      answerInput.value = "";
      render();
      answerInput.focus();
      return;
    }
    if (key === "back") {
      answerInput.value = answerInput.value.slice(0, -1);
      render();
      answerInput.focus();
      return;
    }

    const digit = String(key);
    if (!/^\d$/.test(digit)) return;
    if (answerInput.value.length >= 4) return;
    answerInput.value += digit;
    render();
    answerInput.focus();
  }

  // Wire UI
  btnCheck.addEventListener("click", () => {
    beeps.unlock();
    checkAnswer();
  });
  btnNext.addEventListener("click", () => {
    beeps.unlock();
    if (settings.mode === "timed" && !roundActive) {
      maybeStartTimer();
      setHint("Go go go!", "neutral");
      locked = false;
      answerInput.value = "";
      render();
      answerInput.focus();
      return;
    }
    nextProblem({ keepInput: false });
  });
  btnReset.addEventListener("click", () => {
    beeps.unlock();
    resetScore();
  });
  btnSettings.addEventListener("click", () => {
    beeps.unlock();
    openSettings();
  });
  btnSaveSettings.addEventListener("click", () => {
    beeps.unlock();
    saveSettingsFromDialog();
  });

  // Keyboard: Enter checks.
  answerInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      beeps.unlock();
      checkAnswer();
    }
    if (e.key === "Escape") {
      closeSettings();
    }
  });
  answerInput.addEventListener("input", () => {
    // Keep it numeric-only; on some mobile keyboards, non-digits still appear.
    const cleaned = String(answerInput.value).replace(/[^\d]/g, "");
    if (answerInput.value !== cleaned) answerInput.value = cleaned;
    render();
  });

  document.querySelector(".keypad").addEventListener("click", (e) => {
    const t = e.target;
    if (!(t instanceof HTMLElement)) return;
    const key = t.getAttribute("data-key");
    if (!key) return;
    onKeypad(key);
  });

  // Fallback dialog behavior when <dialog> isn't supported.
  dialogForm.addEventListener("submit", (e) => {
    if (!dialogSupported) {
      e.preventDefault();
      closeSettings();
    }
  });
  dialog.addEventListener("click", (e) => {
    if (dialogSupported) return;
    const t = e.target;
    if (!(t instanceof HTMLElement)) return;
    if (t === dialog) {
      closeSettings();
      return;
    }
    if (t.closest('button[value="close"]')) closeSettings();
  });

  // Resize confetti canvas reliably.
  window.addEventListener("resize", () => {
    const c = document.getElementById("confetti");
    fitCanvasToDisplay(c);
  });

  // Initialize
  nextProblem({ keepInput: false });
  render();
  setHint("Solve it!", "neutral");
  fitCanvasToDisplay(document.getElementById("confetti"));

  // If timed mode is selected, keep it explicit: Next starts timer.
  if (settings.mode === "timed") {
    setHint("Press Next to start the timer!", "neutral");
  }
}

document.addEventListener("DOMContentLoaded", main);
