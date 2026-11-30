(() => {
  "use strict";

  // =====================================================
  // 1. API CONFIGURATION
  // =====================================================

  // Frontend and backend now run on the same address.
  const API_BASE = (
    window.FACESENSE_API_BASE || window.location.origin
  ).replace(/\/$/, "");

  let maxUploadMb = 15; // updated from /api/health

  const $ = (id) => document.getElementById(id);

  const fileInput = $("fileInput");
  const dropzone = $("dropzone");
  const canvas = $("previewCanvas");
  const ctx = canvas.getContext("2d");

  let selectedFile = null;
  let sourceImage = null;
  let lastDetections = [];
  let previewUrl = null;


  // =====================================================
  // 2. GENERAL HELPERS
  // =====================================================

  const genericLabel = (label) =>
    /^(person|face|human|unknown)(\s*#?\s*\d+)?$/i.test(
      String(label || "").trim()
    );

  const confidenceText = (value) => {
    const number = Number(value);

    if (!Number.isFinite(number)) return "—";

    return `${(number * (number <= 1 ? 100 : 1)).toFixed(1)}%`;
  };

  function setNotice(message, isError = false) {
    const element = $("notice");

    if (!element) return;

    element.textContent = message;
    element.classList.toggle("hidden", !message);
    element.classList.toggle("error", isError);
  }

  function setStatus(online, message, model) {
    if ($("sideLed")) {
      $("sideLed").style.background = online
        ? "#2fbf71"
        : "#f0a020";
    }

    if ($("sideStatus")) {
      $("sideStatus").textContent = message;
    }

    if (model) {
      if ($("sideModel")) {
        $("sideModel").textContent = model;
      }

      if ($("modelName")) {
        $("modelName").textContent = model;
      }
    }
  }


  // =====================================================
  // 3. BACKEND HEALTH CHECK
  // =====================================================

  async function checkHealth() {
    try {
      const response = await fetch(
        `${API_BASE}/api/health`,
        {
          method: "GET",
          headers: {
            Accept: "application/json"
          }
        }
      );

      if (!response.ok) {
        throw new Error(
          `Health check returned ${response.status}`
        );
      }

      const data = await response.json();

      const ready = data.configured === true;

      if (Number(data.max_upload_mb) > 0) {
        maxUploadMb = Number(data.max_upload_mb);

        const note = document.querySelector(".size-note");

        if (note) {
          note.textContent = `Maximum file size: ${maxUploadMb} MB`;
        }
      }

      setStatus(
        ready,
        ready
          ? "Connected and ready"
          : "API configuration required",
        data.model || "Frimpong Face Detector"
      );

      if (!ready) {
        setNotice(
          "The backend is running, but the Ultralytics API is not configured. Check your .env configuration.",
          true
        );
      } else {
        setNotice("");
      }

    } catch (error) {

      setStatus(false, "Backend unavailable");

      setNotice(
        "Cannot connect to the Frimpong Face Detect backend. Make sure the FastAPI server is running. " +
        error.message,
        true
      );
    }
  }


  // =====================================================
  // 4. FILE SELECTION
  // =====================================================

  function chooseFile(file) {
    if (!file) return;

    const allowedTypes = [
      "image/jpeg",
      "image/png",
      "image/webp"
    ];

    if (!allowedTypes.includes(file.type)) {
      setNotice(
        "Please choose a JPG, PNG or WEBP image.",
        true
      );
      return;
    }

    if (file.size > maxUploadMb * 1024 * 1024) {
      setNotice(
        `This image is larger than ${maxUploadMb} MB. Choose a smaller image.`,
        true
      );
      return;
    }

    selectedFile = file;
    lastDetections = [];

    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
    }

    $("fileName").textContent = file.name;

    $("fileSize").textContent =
      `${(file.size / 1024).toFixed(1)} KB`;

    $("selectedFile").classList.remove("hidden");
    dropzone.classList.add("hidden");

    $("analyzeBtn").disabled = false;
    $("clearBtn").disabled = false;

    $("resultCaption").textContent = "Ready to analyse";

    $("previewDimensions").textContent = "Loading image...";

    $("detectionCount").textContent = "0 detections";

    setNotice("");

    previewUrl = URL.createObjectURL(file);

    const img = new Image();

    img.onload = () => {

      sourceImage = img;

      drawImage([]);

      $("previewDimensions").textContent =
        `${img.naturalWidth} × ${img.naturalHeight}px`;

      URL.revokeObjectURL(previewUrl);
      previewUrl = null;
    };

    img.onerror = () => {

      setNotice(
        "The selected image could not be previewed.",
        true
      );

      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
        previewUrl = null;
      }
    };

    img.src = previewUrl;
  }


  // =====================================================
  // 5. CLEAR IMAGE AND RESULTS
  // =====================================================

  function clearAll() {

    selectedFile = null;
    sourceImage = null;
    lastDetections = [];

    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
      previewUrl = null;
    }

    fileInput.value = "";

    $("selectedFile").classList.add("hidden");

    dropzone.classList.remove("hidden");

    $("analyzeBtn").disabled = true;
    $("clearBtn").disabled = true;

    $("emptyPreview").classList.remove("hidden");

    canvas.classList.add("hidden");

    $("previewDimensions").textContent =
      "No image selected";

    $("detectionCount").textContent =
      "0 detections";

    $("resultCaption").textContent =
      "Waiting for an image";

    $("primaryContent").innerHTML = `
      <div class="subject-placeholder">?</div>
      <div>
        <h3>Not identified yet</h3>
        <p>Run an analysis to see the primary subject.</p>
      </div>
    `;

    $("primaryConfidence").textContent = "—";

    $("peopleList").innerHTML = `
      <div class="no-people">
        Other detections will appear here.
      </div>
    `;

    $("otherCount").textContent = "0";

    $("loadingOverlay").classList.add("hidden");

    setNotice("");
  }


  // =====================================================
  // 6. EXTRACT MODEL PREDICTIONS
  // =====================================================

  function extractDetections(payload) {

    let raw =
      payload?.detections ||
      payload?.boxes ||
      payload?.predictions ||
      payload?.results;

    if (
      !raw &&
      Array.isArray(payload?.images) &&
      payload.images[0]
    ) {
      raw =
        payload.images[0].predictions ||
        payload.images[0].results ||
        payload.images[0].detections ||
        payload.images[0].objects;
    }

    if (
      Array.isArray(raw) &&
      raw.length === 1 &&
      Array.isArray(raw[0]?.predictions)
    ) {
      raw = raw[0].predictions;
    }

    if (
      Array.isArray(raw) &&
      raw.length === 1 &&
      Array.isArray(raw[0]?.boxes)
    ) {
      raw = raw[0].boxes;
    }

    if (!Array.isArray(raw)) {
      raw = [];
    }

    return raw.map((item) => {

      const box =
        item.box ||
        item.bbox ||
        item;

      let x1 = Number(
        box.x1 ?? box.left
      );

      let y1 = Number(
        box.y1 ?? box.top
      );

      let x2 = Number(
        box.x2 ?? box.right
      );

      let y2 = Number(
        box.y2 ?? box.bottom
      );

      // Handle centre-based bounding boxes.
      if (
        ![
          x1, y1, x2, y2
        ].every(Number.isFinite)
      ) {

        const x = Number(box.x);
        const y = Number(box.y);

        const width = Number(
          box.width ?? box.w
        );

        const height = Number(
          box.height ?? box.h
        );

        if (
          [
            x, y, width, height
          ].every(Number.isFinite)
        ) {

          x1 = x - width / 2;
          y1 = y - height / 2;

          x2 = x + width / 2;
          y2 = y + height / 2;
        }
      }

      // Handle array-based XYXY coordinates.
      if (
        ![
          x1, y1, x2, y2
        ].every(Number.isFinite) &&
        Array.isArray(box.xyxy) &&
        box.xyxy.length >= 4
      ) {

        [
          x1,
          y1,
          x2,
          y2
        ] = box.xyxy.slice(0, 4).map(Number);
      }

      let label =
        item.class_name ||
        item.label ||
        item.name ||
        item.className ||
        item.class ||
        "Person";

      if (typeof label === "object" && label !== null) {
        label = label.name || "Person";
      }

      const confidence = Number(
        item.confidence ??
        item.conf ??
        item.score
      );

      return {
        label: String(label),

        confidence,

        x1,
        y1,
        x2,
        y2
      };

    }).filter((detection) => {

      return (
        detection.label &&
        [
          detection.x1,
          detection.y1,
          detection.x2,
          detection.y2
        ].every(Number.isFinite)
      );

    });
  }


  // =====================================================
  // 7. SELECT PRIMARY DETECTION
  // =====================================================

  function primaryIndex(detections, payload) {

    const declaredIndex = payload?.primary_index;

    if (
      Number.isInteger(declaredIndex) &&
      declaredIndex >= 0 &&
      declaredIndex < detections.length
    ) {
      return declaredIndex;
    }

    const declared = payload?.primary_subject;

    if (declared) {

      const declaredName =
        String(
          declared.name || declared
        ).toLowerCase();

      // Several detections can share a label (e.g. "face"),
      // so pick the most confident one, not the first.
      let match = -1;

      detections.forEach((detection, index) => {

        if (detection.label.toLowerCase() !== declaredName) return;

        if (
          match < 0 ||
          (Number(detection.confidence) || 0) >
          (Number(detections[match].confidence) || 0)
        ) {
          match = index;
        }
      });

      if (match >= 0) return match;
    }

    const named = detections.findIndex(
      detection => !genericLabel(detection.label)
    );

    if (named >= 0) return named;

    if (!detections.length) return -1;

    return detections.reduce(
      (best, detection, index) => {

        return (
          (Number(detection.confidence) || 0) >
          (Number(detections[best].confidence) || 0)
        )
          ? index
          : best;

      },
      0
    );
  }


  // =====================================================
  // 8. DRAW IMAGE AND DETECTION BOXES
  // =====================================================

  function drawImage(detections, payload = {}) {

    if (!sourceImage) return;

    const maxW = 1200;
    const maxH = 900;

    const scale = Math.min(
      maxW / sourceImage.naturalWidth,
      maxH / sourceImage.naturalHeight,
      1
    );

    canvas.width = Math.round(
      sourceImage.naturalWidth * scale
    );

    canvas.height = Math.round(
      sourceImage.naturalHeight * scale
    );

    ctx.clearRect(
      0,
      0,
      canvas.width,
      canvas.height
    );

    ctx.drawImage(
      sourceImage,
      0,
      0,
      canvas.width,
      canvas.height
    );

    if (detections.length) {

      const pIndex = primaryIndex(
        detections,
        payload
      );

      detections.forEach((detection, index) => {

        if (
          ![
            detection.x1,
            detection.y1,
            detection.x2,
            detection.y2
          ].every(Number.isFinite)
        ) {
          return;
        }

        // Detect normalized or pixel coordinates.
        const normalized =
          Math.max(
            Math.abs(detection.x1),
            Math.abs(detection.x2),
            Math.abs(detection.y1),
            Math.abs(detection.y2)
          ) <= 1.5;

        const x = (
          normalized
            ? detection.x1 * sourceImage.naturalWidth
            : detection.x1
        ) * scale;

        const y = (
          normalized
            ? detection.y1 * sourceImage.naturalHeight
            : detection.y1
        ) * scale;

        const width = (
          normalized
            ? (detection.x2 - detection.x1) *
              sourceImage.naturalWidth
            : detection.x2 - detection.x1
        ) * scale;

        const height = (
          normalized
            ? (detection.y2 - detection.y1) *
              sourceImage.naturalHeight
            : detection.y2 - detection.y1
        ) * scale;

        if (width <= 0 || height <= 0) return;

        const color =
          index === pIndex
            ? "#6d5efc"
            : "#0d9488";

        ctx.strokeStyle = color;

        ctx.lineWidth = Math.max(
          2,
          canvas.width / 500
        );

        ctx.strokeRect(
          x,
          y,
          width,
          height
        );

        const label =
          `${detection.label}` +
          (
            Number.isFinite(detection.confidence)
              ? `  ${confidenceText(detection.confidence)}`
              : ""
          );

        ctx.font =
          `600 ${Math.max(12, canvas.width / 65)}px Inter, sans-serif`;

        const textWidth = ctx.measureText(label).width;

        const textHeight = Math.max(
          21,
          canvas.width / 38
        );

        const labelY = Math.max(
          0,
          y - textHeight
        );

        ctx.fillStyle = color;

        ctx.fillRect(
          x,
          labelY,
          textWidth + 14,
          textHeight
        );

        ctx.fillStyle = "#ffffff";

        ctx.fillText(
          label,
          x + 7,
          labelY + textHeight * 0.69
        );

      });
    }

    $("emptyPreview").classList.add("hidden");

    canvas.classList.remove("hidden");
  }


  // =====================================================
  // 9. DISPLAY DETECTION RESULTS
  // =====================================================

  function renderResults(detections, payload) {

    const p = primaryIndex(
      detections,
      payload
    );

    const primary =
      p >= 0
        ? detections[p]
        : null;

    if (primary) {

      $("primaryContent").innerHTML = `
        <div class="subject-placeholder">★</div>
        <div>
          <h3></h3>
          <p>Recognised primary subject</p>
        </div>
      `;

      $("primaryContent").querySelector("h3").textContent =
        primary.label;

      $("primaryConfidence").textContent =
        confidenceText(primary.confidence);

    } else {

      $("primaryContent").innerHTML = `
        <div class="subject-placeholder">—</div>
        <div>
          <h3>No subject identified</h3>
          <p>The model did not return a recognised person label.</p>
        </div>
      `;

      $("primaryConfidence").textContent = "—";
    }

    const others = detections.filter(
      (_, index) => index !== p
    );

    $("otherCount").textContent = others.length;

    $("peopleList").innerHTML = "";

    if (!others.length) {

      $("peopleList").innerHTML = `
        <div class="no-people">
          No additional detections found.
        </div>
      `;
    }

    others.forEach((detection, index) => {

      const row = document.createElement("div");

      row.className = "person-row";

      const avatar = document.createElement("div");

      avatar.className = "person-avatar";

      avatar.textContent =
        `${index + 1}`.padStart(2, "0");

      const info = document.createElement("div");

      info.className = "person-info";

      const name = document.createElement("strong");

      name.textContent = detection.label;

      const sub = document.createElement("small");

      sub.textContent = "Additional detection";

      info.append(name, sub);

      const confidence = document.createElement("span");

      confidence.className = "confidence";

      confidence.textContent =
        confidenceText(detection.confidence);

      row.append(
        avatar,
        info,
        confidence
      );

      $("peopleList").append(row);

    });

    $("detectionCount").textContent =
      `${detections.length} detection${detections.length === 1 ? "" : "s"}`;

    $("resultCaption").textContent =
      detections.length
        ? "Analysis complete"
        : "No detections returned";
  }


  // =====================================================
  // 10. SEND IMAGE TO FASTAPI BACKEND
  // =====================================================

  async function analyse() {

    if (!selectedFile) return;

    $("analyzeBtn").disabled = true;

    $("loadingOverlay").classList.remove("hidden");

    setNotice("");

    $("resultCaption").textContent =
      "Analysing image...";

    try {

      const form = new FormData();

      form.append(
        "file",
        selectedFile
      );

      const response = await fetch(
        `${API_BASE}/api/detect`,
        {
          method: "POST",
          body: form
        }
      );

      const payload = await response.json().catch(
        () => ({})
      );

      if (!response.ok) {

        throw new Error(
          payload.detail ||
          payload.error ||
          `Detection request failed (${response.status})`
        );
      }

      if (payload.success === false) {

        throw new Error(
          payload.message ||
          "The model could not process the image."
        );
      }

      const detections = extractDetections(payload);

      lastDetections = detections;

      drawImage(
        detections,
        payload
      );

      renderResults(
        detections,
        payload
      );

      if (!detections.length) {

        setNotice(
          "The API request completed successfully, but no valid detection boxes were returned. Check the backend prediction response and bounding-box format."
        );
      } else {

        setNotice("");
      }

    } catch (error) {

      setNotice(
        error.message ||
        "An unexpected error occurred during inference.",
        true
      );

      $("resultCaption").textContent =
        "Analysis failed";

    } finally {

      $("loadingOverlay").classList.add("hidden");

      $("analyzeBtn").disabled =
        !selectedFile;
    }
  }


  // =====================================================
  // 11. EVENT LISTENERS
  // =====================================================

  $("browseBtn").addEventListener(
    "click",
    (event) => {
      event.stopPropagation();
      fileInput.click();
    }
  );

  dropzone.addEventListener(
    "click",
    () => fileInput.click()
  );

  dropzone.addEventListener(
    "keydown",
    (event) => {

      if (
        event.key === "Enter" ||
        event.key === " "
      ) {

        event.preventDefault();

        fileInput.click();
      }
    }
  );

  fileInput.addEventListener(
    "change",
    () => chooseFile(fileInput.files[0])
  );

  ["dragenter", "dragover"].forEach(
    (type) => {

      dropzone.addEventListener(
        type,
        (event) => {

          event.preventDefault();

          dropzone.classList.add("dragover");
        }
      );
    }
  );

  ["dragleave", "drop"].forEach(
    (type) => {

      dropzone.addEventListener(
        type,
        (event) => {

          event.preventDefault();

          dropzone.classList.remove("dragover");
        }
      );
    }
  );

  dropzone.addEventListener(
    "drop",
    (event) => {

      const file = event.dataTransfer.files[0];

      chooseFile(file);
    }
  );

  $("analyzeBtn").addEventListener(
    "click",
    analyse
  );

  $("clearBtn").addEventListener(
    "click",
    clearAll
  );

  $("removeFile").addEventListener(
    "click",
    clearAll
  );


  // =====================================================
  // 12. INITIALISE APPLICATION
  // =====================================================

  checkHealth();

})();
