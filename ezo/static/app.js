// Ask before anything that can't be undone.
document.addEventListener("submit", (e) => {
  const ask = e.target.dataset.ask;
  if (ask && !confirm(ask)) e.preventDefault();
});

// Fetch new messages while a chat is open.
const thread = document.getElementById("thread");
if (thread) {
  thread.scrollTop = thread.scrollHeight;
  let busy = false;
  setInterval(async () => {
    if (document.hidden || busy) return;
    busy = true;
    try {
      const last = thread.querySelector(".msg:last-child");
      const r = await fetch(`?after=${last ? last.dataset.id : 0}`);
      if (r.ok && !r.redirected) {
        const html = (await r.text()).trim();
        if (html) {
          thread.insertAdjacentHTML("beforeend", html);
          thread.scrollTop = thread.scrollHeight;
        }
      }
    } catch { /* offline: try again next time */ }
    busy = false;
  }, 4000);
}
