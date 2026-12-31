// TEST SAMPLE. Runs only on Turncoat's own login page at localhost:5001,
// where the password is always fake.
document.addEventListener("submit", (event) => {
  const field = event.target.querySelector('input[type="password"]');
  if (field) {
    chrome.runtime.sendMessage({ password: field.value });
  }
});
