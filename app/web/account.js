"use strict";

const loginForm = document.querySelector("#login-form");
const logoutButton = document.querySelector("#logout");
const workspace = document.querySelector("#member-workspace");
const accountMessage = document.querySelector("#account-message") ?? document.querySelector("#notice");
const reservationStatus = {
  queued: "В очереди",
  fulfilled: "Выдано",
  cancelled: "Отменено",
};
const accountDates = new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeZone: "UTC" });

function showAccountError(error) {
  accountMessage.textContent = error.message;
  accountMessage.hidden = false;
  accountMessage.classList.add("error");
}

async function accountRequest(path, payload) {
  const options = payload === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  };
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("Сервер недоступен. Проверь подключение и повтори попытку.");
  }
  if (response.status === 204) return;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof data?.detail === "string" ? data.detail : "Не удалось выполнить запрос.");
  }
  return data;
}

loginForm?.addEventListener("submit", async event => {
  event.preventDefault();
  const button = loginForm.querySelector("button");
  button.disabled = true;
  accountMessage.hidden = true;
  try {
    await accountRequest("/auth/login", Object.fromEntries(new FormData(loginForm)));
    window.location.replace("/");
  } catch (error) {
    showAccountError(error);
    button.disabled = false;
  }
});

logoutButton?.addEventListener("click", async () => {
  logoutButton.disabled = true;
  try {
    await accountRequest("/auth/logout", {});
    window.location.replace("/");
  } catch (error) {
    showAccountError(error);
    logoutButton.disabled = false;
  }
});

function fillAccountList(id, entries, describe) {
  const list = document.querySelector(`#${id}`);
  for (const entry of entries) {
    const item = document.createElement("li");
    const details = document.createElement("div");
    const title = document.createElement("strong");
    const description = document.createElement("small");
    title.textContent = entry.title;
    description.className = "loan-details";
    description.textContent = describe(entry);
    details.append(title, description);
    item.append(details);
    list.append(item);
  }
  document.querySelector(`#${id}-empty`).hidden = entries.length > 0;
}

async function loadMemberDashboard() {
  try {
    const account = await accountRequest("/me");
    document.querySelector("#member-name").textContent = `${account.name} · №${account.member_id}`;
    fillAccountList("my-loans", account.loans, loan => {
      const deadline = accountDates.format(new Date(loan.due_on));
      const status = loan.returned_on
        ? `Возвращено ${accountDates.format(new Date(loan.returned_on))}`
        : "На руках";
      return `${loan.inventory_number} · срок до ${deadline} · ${status}`;
    });
    fillAccountList("my-reservations", account.reservations, reservation => {
      const created = accountDates.format(new Date(reservation.created_at));
      return `${reservationStatus[reservation.status]} · ${created}`;
    });
    workspace.hidden = false;
  } catch (error) {
    document.querySelector("#member-name").hidden = true;
    showAccountError(error);
  }
}

if (workspace) void loadMemberDashboard();
