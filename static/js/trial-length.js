// "3 days", "7 days"... fill the trial end date, counting from now.
// The user can still edit the date. The form works without this file.
(function () {
  const group = document.getElementById("trial-length");
  const input = document.getElementById(group.dataset.input);
  const status = group.querySelector("[role=status]");

  // The server reads the date in this time zone, so write it in the same one.
  // The Swedish format is "2026-12-20 14:05", almost what the input needs.
  function inputText(date) {
    const text = date.toLocaleString("sv-SE", {
      timeZone: group.dataset.timeZone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
    return text.replace(" ", "T");
  }

  group.querySelectorAll("[data-days]").forEach(function (button) {
    button.addEventListener("click", function () {
      const end = new Date();
      end.setTime(end.getTime() + Number(button.dataset.days) * 24 * 60 * 60 * 1000);
      input.value = inputText(end);
      status.textContent = "End date set to " + button.textContent + " from now.";
    });
  });
  // The message is wrong as soon as the user edits the date.
  input.addEventListener("input", function () {
    status.textContent = "";
  });

  group.hidden = false;
})();
