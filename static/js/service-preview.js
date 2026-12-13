// Updates the tile above the service form while the admin types.
// Without this file the tile shows what is saved.
function servicePreview() {
  const tile = document.getElementById("service-preview");
  if (!tile) return;
  const form = tile.closest(".lg-form-card").querySelector("form");
  const name = tile.querySelector("[data-preview-name]");
  const letter = tile.querySelector(".lg-logo-letter");
  const savedImage = tile.querySelector("img");
  const upload = form.elements.uploaded_logo;
  const remove = form.elements["uploaded_logo-clear"];
  const image = savedImage || document.createElement("img");
  const savedSource = savedImage ? savedImage.src : "";

  // The same choice as readable_text_colour() in service_logos.py: white on dark colours, else ink.
  function textColour(hex) {
    const [red, green, blue] = [1, 3, 5].map(function (start) {
      const c = parseInt(hex.slice(start, start + 2), 16) / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    const brightness = 0.2126 * red + 0.7152 * green + 0.0722 * blue;
    return brightness < 0.24 ? "var(--grey-0)" : "var(--grey-900)";
  }

  function update() {
    const typed = form.elements.name.value.trim();
    name.textContent = typed || "New service";
    letter.textContent = typed.charAt(0).toUpperCase();
    const colour = form.elements.brand_color.value.trim();
    if (/^#[0-9a-f]{6}$/i.test(colour)) {
      letter.style.background = colour;
      letter.style.color = textColour(colour);
    }
  }

  function updateLogo() {
    const file = upload.files[0];
    if (file) image.src = URL.createObjectURL(file);
    else if (savedSource) image.src = savedSource;
    const show = Boolean(file || (savedSource && !(remove && remove.checked)));
    if (show && !image.isConnected) {
      image.alt = "";
      letter.before(image);
    }
    image.hidden = !show;
    letter.hidden = show;
  }

  form.addEventListener("input", update);
  form.addEventListener("change", updateLogo);
  update();
}
servicePreview();
document.addEventListener("panel:filled", servicePreview); // the form in the side panel
