// Pendaftaran event dan inisialisasi. Dimuat paling akhir.
tabCapture.addEventListener("click", () => switchTab("capture"));
tabSegmentation.addEventListener("click", () => {
  switchTab("segmentation");
  // Belum ada gambar/hasil yang dibuka: pakai folder simpan Akuisisi.
  if (!segActiveFolder && selectedFolder) setSegActiveFolder(selectedFolder);
});
tabRating.addEventListener("click", () => {
  switchTab("rating");
  // Ikuti folder simpan Akuisisi selama penilai belum memilih folder sendiri.
  if (!ratingFolderChosen && selectedFolder && selectedFolder !== ratingFolder) setRatingFolder(selectedFolder);
  else if (!ratingItem) loadRatingItem(); // mungkin ada citra baru sejak terakhir dibuka
});

ratingRater.value = localStorage.getItem("adt-rater") || "";
ratingRater.addEventListener("change", () => {
  localStorage.setItem("adt-rater", ratingRater.value.trim());
  ratingHistory.length = 0;
  loadRatingItem();
});
document.getElementById("btnRatingFolder").addEventListener("click", selectRatingFolder);
btnRateOk.addEventListener("click", () => setRatingVerdict("layak"));
btnRateBad.addEventListener("click", () => setRatingVerdict("tidak"));
ratingReasons.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-reason]");
  if (btn) toggleRatingReason(btn.dataset.reason);
});
btnRateNext.addEventListener("click", submitRating);
btnRatePrev.addEventListener("click", () => {
  if (ratingHistory.length) loadRatingItem(ratingHistory.pop());
});
btnSegSelectImage.addEventListener("click", doSelectSegmentationImage);
btnLoadSegmentation.addEventListener("click", doLoadSegmentationResult);
btnRunSegmentation.addEventListener("click", doRunSegmentation);
btnSaveSegmentation.addEventListener("click", doSaveSegmentation);
btnSendToSegmentation.addEventListener("click", sendCaptureToSegmentation);
segTabSource.addEventListener("click", () => switchSegImageTab("source"));
segTabResult.addEventListener("click", () => switchSegImageTab("result"));
segClassTabTable.addEventListener("click", () => switchSegClassTab("table"));
segClassTabChart.addEventListener("click", () => switchSegClassTab("chart"));

btnSegAddCell.addEventListener("click", toggleSegAddMode);
btnSegCellShrink.addEventListener("click", () => resizeActiveCell(1 / 1.1));
btnSegCellGrow.addEventListener("click", () => resizeActiveCell(1.1));
segShowNumbersCheckbox.addEventListener("change", () => {
  segShowCellNumbers = segShowNumbersCheckbox.checked;
  renderSegmentationOverlay();
});
btnSegZoomIn.addEventListener("click", () => setSegZoom(segZoom + 0.25));
btnSegZoomOut.addEventListener("click", () => setSegZoom(segZoom - 0.25));
btnSegZoomReset.addEventListener("click", resetSegZoom);
segSourceBody.addEventListener("wheel", handleSegWheelZoom, { passive: false });
segResultBody.addEventListener("wheel", handleSegWheelZoom, { passive: false });
segSourceBody.addEventListener("mousedown", segMouseDown);
segResultBody.addEventListener("mousedown", segMouseDown);
window.addEventListener("mousemove", segMouseMove);
window.addEventListener("mouseup", segMouseUp);

btnSegPatientSummary.addEventListener("click", doLoadSegPatientSummary);
btnSegBatchRun.addEventListener("click", doSegBatchRun);
btnSegListResults.addEventListener("click", doLoadSegResultsListButton);
btnSegExportReport.addEventListener("click", doExportSegReport);
btnSegExportCoco.addEventListener("click", doExportSegDatasetCoco);
segResultsFilter.addEventListener("input", applySegResultsFilter);
segSelectAllCells.addEventListener("change", toggleSegSelectAll);
btnSegBulkApply.addEventListener("click", doSegBulkApply);
btnSegMarkRestCorrect.addEventListener("click", doSegMarkRestCorrect);
btnSegSaveModelConfig.addEventListener("click", doSaveSegModelConfig);

btnConnectCamera.addEventListener("click", connectCamera);
if (btnCameraSettings) btnCameraSettings.addEventListener("click", openCameraSettings);
btnRefreshCameras.addEventListener("click", loadCameras);
btnCapture.addEventListener("click", doCapture);
btnResetPeak.addEventListener("click", resetFocusPeak);
btnFolder.addEventListener("click", doSelectFolder);
btnSave.addEventListener("click", doSave);
btnSummary.addEventListener("click", loadFolderSummary);
btnCloseSummary.addEventListener("click", () => {
  summaryPanel.classList.add("summary-hidden");
});
patientNameInput.addEventListener("input", () => {
  updateSaveButtonState();
  renderPatientExisting();
  saveSession();
});
resolutionSelect.addEventListener("change", saveSession);
autoToggle.addEventListener("change", () => setAutoMode(autoToggle.checked));
focusOverlayToggle.addEventListener("change", () => {
  if (!focusOverlayToggle.checked) focusOverlay.classList.add("view-hidden");
  else focusLiveToggle.checked = true; // overlay diperbarui lewat poll fokus live
});

document.getElementById("btnTheme").addEventListener("click", toggleTheme);

// Layar penuh (setara F11): bar tab/alamat hilang tanpa perlu mode kiosk atau keyboard.
const btnFullscreen = document.getElementById("btnFullscreen");
if (!document.fullscreenEnabled) btnFullscreen.classList.add("view-hidden");
btnFullscreen.addEventListener("click", () => {
  const req = document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
  req.catch(() => showToast("Browser menolak layar penuh."));
});
document.addEventListener("fullscreenchange", () => {
  const on = !!document.fullscreenElement;
  btnFullscreen.setAttribute("aria-pressed", String(on));
  btnFullscreen.setAttribute("aria-label", on ? "Keluar dari layar penuh" : "Layar penuh");
  btnFullscreen.title = on ? "Keluar dari layar penuh" : "Layar penuh (sembunyikan bar browser)";
  btnFullscreen.querySelector("use").setAttribute("href", on ? "#i-shrink" : "#i-expand");
});
document.getElementById("btnOpenSettings").addEventListener("click", () =>
  document.getElementById("settingsDialog").showModal()
);
document.getElementById("btnOpenReport").addEventListener("click", () =>
  document.getElementById("reportDialog").showModal()
);
document.querySelectorAll("dialog [data-close]").forEach((btn) =>
  btn.addEventListener("click", () => btn.closest("dialog").close())
);
segInspector.addEventListener("click", handleInspectorClick);
document.getElementById("btnExportComparison").addEventListener("click", async () => {
  if (!segActiveFolder) {
    showToast("Buka satu hasil (atau proses satu folder) dulu supaya tahu folder yang mau dibandingkan.");
    return;
  }
  const res = await fetch("/api/segmentation/export-comparison", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ folder: segActiveFolder, patientId: segPatientNameInput.value.trim() }),
  });
  const data = await res.json();
  if (data.ok) showToast("File perbandingan tersimpan: " + data.filename);
  else if (!data.offline) showError(data.message || "Gagal membuat file perbandingan.");
});
document.getElementById("btnPatientReport").addEventListener("click", () => {
  const patient = segPatientNameInput.value.trim();
  if (!segActiveFolder || !patient) {
    showToast("Isi inisial pasien dan buka satu hasil (atau proses satu folder) dulu.");
    return;
  }
  window.open(`/laporan?folder=${encodeURIComponent(segActiveFolder)}&patient=${encodeURIComponent(patient)}`, "_blank");
});

// Urutan saat halaman dibuka: kamera -> sesi tersimpan -> cek perangkat ->
// tawaran pemulihan (satu dialog pada satu waktu).
loadCameras().then(async () => {
  await restoreCameraStatusIfConnected();
  await restoreSession();
  await showStartupCheckIfNeeded();
  await offerCaptureRecovery();
  await offerSegDraftRecovery();
});
setInterval(refreshSystemStatus, 60000);
loadClassLegend();
loadSegModelStatus();
loadAttrVocab();
updateSaveButtonState();
renderInspector();
setInterval(checkCameraStatus, 2000);
setInterval(pollFocusLive, 700);
