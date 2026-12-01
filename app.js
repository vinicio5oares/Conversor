const pdfPicker = document.querySelector("#pdf-picker");
const epubPicker = document.querySelector("#epub-picker");
const pdfButton = document.querySelector("#convert-pdf");
const epubButton = document.querySelector("#convert-epub");
const documentList = document.querySelector("#document-list");
const uploadProgress = document.querySelector("#upload-progress");
const uploadStatus = document.querySelector("#upload-status");
const uploadPercent = document.querySelector("#upload-percent");
const uploadBar = document.querySelector("#upload-bar");
const toast = document.querySelector("#toast");
const navLinks = [...document.querySelectorAll(".nav-link")];
const playerEmpty = document.querySelector("#player-empty");
const playerContent = document.querySelector("#player-content");
const playerTitle = document.querySelector("#player-title");
const playerPartLabel = document.querySelector("#player-part-label");
const audioPlayer = document.querySelector("#audio-player");
const audioPlaylist = document.querySelector("#audio-playlist");
const downloadAudio = document.querySelector("#download-audio");
const previousPartButton = document.querySelector("#previous-part");
const nextPartButton = document.querySelector("#next-part");

const MAX_UPLOAD_BYTES = 2 * 1024 ** 3;
let toastTimeout;
let activePlaylist = [];
let activePartIndex = -1;

function showToast(message) {
  toast.textContent = message;
  toast.classList.add("is-visible");
  window.clearTimeout(toastTimeout);
  toastTimeout = window.setTimeout(() => toast.classList.remove("is-visible"), 5000);
}

function setUploadProgress(label, percent) {
  uploadProgress.hidden = false;
  uploadStatus.textContent = label;
  uploadPercent.textContent = `${Math.round(percent)}%`;
  uploadBar.value = Math.max(0, Math.min(100, percent));
}

function createJobCard(file) {
  if (!documentList.classList.contains("has-jobs")) {
    documentList.replaceChildren();
    documentList.classList.add("has-jobs");
  }

  const card = document.createElement("article");
  card.className = "job-card";

  const cover = document.createElement("span");
  cover.className = "file-cover";
  cover.setAttribute("aria-hidden", "true");
  cover.textContent = file.name.split(".").pop().slice(0, 5).toUpperCase();

  const details = document.createElement("div");
  details.className = "job-details";

  const title = document.createElement("h3");
  title.className = "job-title";
  title.textContent = file.name;
  title.title = file.name;

  const status = document.createElement("p");
  status.className = "job-status";
  status.textContent = "Enviando arquivo…";

  const progress = document.createElement("progress");
  progress.className = "job-progress";
  progress.max = 100;
  progress.value = 0;
  progress.setAttribute("aria-label", `Progresso de ${file.name}`);

  const error = document.createElement("p");
  error.className = "job-error";

  const actions = document.createElement("div");
  actions.className = "job-actions";

  details.append(title, status, progress, error, actions);
  card.append(cover, details);
  documentList.prepend(card);

  return { card, status, progress, error, actions, fileName: file.name };
}

function updateJobCard(card, state) {
  const unitProgress = state.units_total
    ? ` · ${state.units_done}/${state.units_total} ${state.unit_label}`
    : "";
  card.status.textContent = `${state.phase}${unitProgress}`;
  card.progress.value = state.progress;
  card.card.dataset.status = state.status;
  card.error.textContent = state.error || "";
}

function addActionButton(container, text, action) {
  const button = document.createElement("button");
  button.className = "button button-outline button-small";
  button.type = "button";
  button.textContent = text;
  button.addEventListener("click", action);
  container.append(button);
}

function activatePlayer(state) {
  activePlaylist = state.audio_parts || [];
  activePartIndex = -1;
  playerTitle.textContent = state.filename;
  downloadAudio.href = state.download_url;
  playerEmpty.hidden = true;
  playerContent.hidden = false;

  audioPlaylist.replaceChildren();
  activePlaylist.forEach((part, index) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.className = "playlist-part";
    button.type = "button";
    button.textContent = part.label;
    button.addEventListener("click", () => playPart(index, true));
    item.append(button);
    audioPlaylist.append(item);
  });

  playPart(0, false);
  document.querySelector("#reproducao").scrollIntoView({ behavior: "smooth" });
}

function playPart(index, startPlayback) {
  if (index < 0 || index >= activePlaylist.length) return;

  activePartIndex = index;
  const part = activePlaylist[index];
  audioPlayer.src = part.url;
  audioPlayer.load();
  playerPartLabel.textContent = part.label;
  [...audioPlaylist.querySelectorAll(".playlist-part")].forEach((button, buttonIndex) => {
    button.classList.toggle("is-current", buttonIndex === index);
    if (buttonIndex === index) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  });
  previousPartButton.disabled = index === 0;
  nextPartButton.disabled = index === activePlaylist.length - 1;

  if (startPlayback) {
    audioPlayer.play().catch(() => showToast("Não foi possível iniciar a reprodução neste navegador."));
  }
}

function completeJobCard(card, state) {
  updateJobCard(card, state);
  const playableState = {
    ...state,
    audio_parts: Array.from({ length: state.parts_total }, (_, index) => ({
      label: `Parte ${index + 1} de ${state.parts_total}`,
      url: `/api/jobs/${state.id}/parts/${index + 1}`,
    })),
  };
  addActionButton(card.actions, "Abrir reprodução", () => activatePlayer(playableState));
}

async function pollJob(jobId, card, failures = 0) {
  try {
    const response = await fetch(`/api/jobs/${jobId}`, { cache: "no-store" });
    const state = await response.json();
    if (!response.ok) throw new Error(state.error || "Não foi possível consultar a conversão.");

    updateJobCard(card, state);
    setUploadProgress(
      `${state.phase}${state.units_total ? ` · ${state.units_done}/${state.units_total} ${state.unit_label}` : ""}`,
      state.progress,
    );

    if (state.status === "done") {
      completeJobCard(card, state);
      setUploadProgress("Conversão concluída", 100);
      showToast(`Áudio de “${state.filename}” pronto para reprodução.`);
      return;
    }

    if (state.status === "failed") {
      setUploadProgress("Conversão interrompida", state.progress);
      showToast(state.error || "A conversão falhou. Consulte a mensagem no cartão do livro.");
      return;
    }

    window.setTimeout(() => pollJob(jobId, card), 900);
  } catch (error) {
    if (failures >= 5) {
      card.status.textContent = "Sem conexão com o servidor; a conversão pode continuar em execução.";
      showToast(error.message || "Não foi possível acompanhar a conversão.");
      window.setTimeout(() => pollJob(jobId, card, 0), 5000);
      return;
    }
    card.status.textContent = "Reconectando ao servidor local…";
    window.setTimeout(() => pollJob(jobId, card, failures + 1), 1500);
  }
}

function uploadAndConvert(file, expectedExtension, button, picker) {
  picker.value = "";
  if (!file) return;

  if (location.protocol === "file:") {
    showToast("Inicie o servidor local com python server.py.");
    return;
  }

  const extension = file.name.split(".").pop().toLowerCase();
  if (extension !== expectedExtension) {
    showToast(`Selecione um arquivo .${expectedExtension}.`);
    return;
  }
  if (!file.size) {
    showToast("O arquivo selecionado está vazio.");
    return;
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    showToast("O arquivo excede o limite local de 2 GB.");
    return;
  }

  const card = createJobCard(file);
  const request = new XMLHttpRequest();
  button.disabled = true;
  setUploadProgress(`Enviando ${file.name}`, 0);

  request.open("POST", "/api/jobs");
  request.setRequestHeader("Content-Type", "application/octet-stream");
  request.setRequestHeader("X-File-Name", encodeURIComponent(file.name));
  request.upload.addEventListener("progress", (event) => {
    if (!event.lengthComputable) return;
    const percent = (event.loaded / event.total) * 100;
    card.status.textContent = `Enviando arquivo · ${Math.round(percent)}%`;
    card.progress.value = percent;
    setUploadProgress(`Enviando ${file.name}`, percent);
  });

  request.addEventListener("load", () => {
    let response;
    try {
      response = JSON.parse(request.responseText);
    } catch {
      response = { error: "O servidor retornou uma resposta inválida." };
    }

    if (request.status !== 202) {
      const message = response.error || (
        request.status === 404 || request.status === 501
          ? "A API de conversão não está ativa. Inicie o servidor com python server.py."
          : `Falha no envio (HTTP ${request.status}).`
      );
      card.status.textContent = "Não foi possível iniciar a conversão.";
      card.error.textContent = message;
      setUploadProgress("Falha no envio", 0);
      showToast(message);
      button.disabled = false;
      return;
    }

    pollJob(response.id, card);
    button.disabled = false;
  });

  request.addEventListener("error", () => {
    const message = "Não foi possível conectar ao servidor local. Inicie-o com python server.py.";
    card.status.textContent = "Envio não concluído.";
    card.error.textContent = message;
    setUploadProgress("Falha de conexão", 0);
    showToast(message);
    button.disabled = false;
  });

  request.addEventListener("abort", () => {
    card.status.textContent = "Envio cancelado.";
    button.disabled = false;
  });
  request.send(file);
}

pdfButton.addEventListener("click", () => pdfPicker.click());
epubButton.addEventListener("click", () => epubPicker.click());
pdfPicker.addEventListener("change", () => {
  uploadAndConvert(pdfPicker.files[0], "pdf", pdfButton, pdfPicker);
});
epubPicker.addEventListener("change", () => {
  uploadAndConvert(epubPicker.files[0], "epub", epubButton, epubPicker);
});

audioPlayer.addEventListener("ended", () => {
  if (activePartIndex < activePlaylist.length - 1) playPart(activePartIndex + 1, true);
});
previousPartButton.addEventListener("click", () => playPart(activePartIndex - 1, true));
nextPartButton.addEventListener("click", () => playPart(activePartIndex + 1, true));

function updateActiveNavigation() {
  const activeHref = window.location.hash || "#inicio";
  navLinks.forEach((link) => {
    const isActive = link.getAttribute("href") === activeHref;
    link.classList.toggle("is-active", isActive);
    if (isActive) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
}

window.addEventListener("hashchange", updateActiveNavigation);
updateActiveNavigation();
