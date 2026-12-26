// Sayfa bu dosya olmadan da çalışır; burada yalnızca kolaylıklar var.
document.documentElement.classList.add("js");

// PDF'i pencerenin herhangi bir yerine bırakmak yeterli.
const yukle = document.querySelector("form.yukle");
if (yukle) {
  const dosya = yukle.querySelector("input[type=file]"), yazi = yukle.querySelector("b"), kok = document.documentElement;
  const gonder = () => { kok.classList.add("okunuyor"); yazi.textContent = `${dosya.files.length} dosya okunuyor…`; yukle.submit(); };
  let derinlik = 0;
  const dosyaMi = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
  addEventListener("dragenter", (e) => { if (dosyaMi(e)) { derinlik++; kok.classList.add("ustunde"); } });
  addEventListener("dragleave", (e) => { if (dosyaMi(e) && --derinlik <= 0) { derinlik = 0; kok.classList.remove("ustunde"); } });
  addEventListener("dragover", (e) => { if (dosyaMi(e)) e.preventDefault(); });
  addEventListener("drop", (e) => {
    if (!dosyaMi(e)) return;
    e.preventDefault(); kok.classList.remove("ustunde");
    if (e.dataTransfer.files.length) { dosya.files = e.dataTransfer.files; gonder(); }
  });
  dosya.addEventListener("change", () => dosya.files.length && gonder());
}

document.addEventListener("click", async (e) => {
  const d = e.target.closest("[data-kopyala]");
  if (!d) return;
  const pre = d.closest(".mesaj").querySelector("pre"), eski = d.textContent;
  try { await navigator.clipboard.writeText(pre.textContent); d.textContent = "Kopyalandı"; }
  catch { getSelection().selectAllChildren(pre); d.textContent = "Seçildi, Ctrl+C yap"; }  // http üzerinde pano kapalı olabilir
  setTimeout(() => { d.textContent = eski; }, 2500);
});

// Formda bir kutuya tıklayınca değerin belgedeki yeri mavi çerçeveyle görünür.
document.querySelectorAll("[data-yer]").forEach((alan) => {
  const kutu = document.querySelector(`.goster[data-alan="${alan.dataset.yer}"]`);
  if (!kutu) return;
  alan.addEventListener("focus", () => { kutu.style.display = "block"; });
  alan.addEventListener("blur", () => { kutu.style.display = "none"; });
});
