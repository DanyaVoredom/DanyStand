(() => {
  const list = document.getElementById("checksum-list");
  if (!list) return;
  list.querySelectorAll("code").forEach((code) => {
    code.title = "Нажми, чтобы скопировать SHA-256";
    code.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(code.textContent.trim());
        code.classList.add("copied");
        setTimeout(() => code.classList.remove("copied"), 700);
      } catch (_) {}
    });
  });
})();
