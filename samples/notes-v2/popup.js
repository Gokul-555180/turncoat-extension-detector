const note = document.getElementById("note");
const status = document.getElementById("status");

chrome.storage.local.get("note").then((saved) => {
  note.value = saved.note ?? "";
});

document.getElementById("save").addEventListener("click", async () => {
  await chrome.storage.local.set({ note: note.value });
  status.textContent = "Saved";
});
