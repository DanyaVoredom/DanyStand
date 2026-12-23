(() => {
  const list = document.getElementById("checksum-list");
  if (list) {
    list.querySelectorAll("code").forEach((code) => {
      code.title = "Нажми, чтобы скопировать SHA-256";
      code.style.cursor = "pointer";
      code.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(code.textContent.trim());
          const old = code.style.color;
          code.style.color = "#36e27b";
          setTimeout(() => {
            code.style.color = old;
          }, 700);
        } catch (_) {}
      });
    });
  }
})();
