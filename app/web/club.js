"use strict";

const member = document.querySelector("#member");
const search = document.querySelector("#search");
const gamesList = document.querySelector("#games");
const copy = document.querySelector("#copy");
const due = document.querySelector("#due");
const issue = document.querySelector("#issue");
const loansList = document.querySelector("#loans");
const notice = document.querySelector("#notice");
const retry = document.querySelector("#retry");
const gameTemplate = document.querySelector("#game-row");
const loanTemplate = document.querySelector("#loan-row");

let games = [];
let copies = [];
let freeCopies = [];
let loans = [];
let selectedGameId = null;
let ready = false;
let busy = false;

const dates = new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeZone: "UTC" });

function localDate(date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

due.min = localDate(new Date());
const nextWeek = new Date();
nextWeek.setDate(nextWeek.getDate() + 7);
due.value = localDate(nextWeek);

async function request(path, payload) {
  const options = payload === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  };
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("Нет связи с приложением. Проверь, запущен ли сервер.");
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = body?.detail;
    if (typeof detail === "string") throw new Error(detail);
    if (response.status === 422) throw new Error("Проверь данные формы.");
    throw new Error(`Запрос завершился с ошибкой (${response.status}).`);
  }
  return body;
}

function showNotice(message, error = false) {
  notice.hidden = !message;
  notice.textContent = message;
  notice.classList.toggle("error", error);
}

function renderCatalog() {
  const query = search.value.trim().toLocaleLowerCase("ru");
  const visibleGames = games.filter(game => game.title.toLocaleLowerCase("ru").includes(query));
  gamesList.replaceChildren(...visibleGames.map(game => {
    const row = gameTemplate.content.cloneNode(true);
    const button = row.querySelector("button");
    button.disabled = busy || !ready;
    button.setAttribute("aria-pressed", String(game.id === selectedGameId));
    row.querySelector("strong").textContent = game.title;
    row.querySelector(".queue").textContent = game.queue_length ? `В очереди: ${game.queue_length}` : "";
    const availability = row.querySelector(".availability");
    availability.textContent = game.free_copies ? `Свободно: ${game.free_copies}` : "Нет свободных";
    availability.classList.toggle("available", game.free_copies > 0);
    button.addEventListener("click", () => {
      selectedGameId = game.id;
      render();
      gamesList.querySelector('[aria-pressed="true"]')?.focus();
    });
    return row;
  }));
  const note = document.querySelector("#catalog-note");
  note.hidden = visibleGames.length > 0;
  note.textContent = ready ? "Игры не найдены." : "Каталог пока недоступен.";
}

function renderIssue() {
  const game = games.find(item => item.id === selectedGameId);
  const options = freeCopies.filter(item => item.game_id === selectedGameId);
  const lastCopy = copy.value;
  document.querySelector("#selected-game").textContent = game?.title ?? "Выбери игру в каталоге";
  copy.replaceChildren(new Option(
    options.length ? "Выбери экземпляр" : "Нет свободных экземпляров", "",
  ));
  for (const item of options) copy.add(new Option(item.inventory_number, item.id));
  if (options.some(item => String(item.id) === lastCopy)) copy.value = lastCopy;
  else if (options.length === 1) copy.value = String(options[0].id);
  copy.disabled = busy || !ready || !options.length;
  due.disabled = busy || !ready;
  document.querySelector("#issue-hint").textContent = game?.queue_length
    ? "Игра выдаётся первому участнику в очереди."
    : "";
  updateIssueButton();
}

function updateIssueButton() {
  issue.disabled = busy || !ready || !member.value || !copy.value || !due.value;
}

function renderLoans() {
  loansList.replaceChildren(...loans.map(loan => {
    const row = loanTemplate.content.cloneNode(true);
    const item = copies.find(entry => entry.id === loan.copy_id);
    const game = games.find(entry => entry.id === item?.game_id);
    const title = game?.title ?? `Экземпляр №${loan.copy_id}`;
    const overdue = loan.due_on < localDate(new Date());
    row.querySelector("strong").textContent = title;
    const details = row.querySelector(".loan-details");
    const date = dates.format(new Date(loan.due_on));
    details.textContent = [item?.inventory_number, `до ${date}`, overdue ? "Просрочено" : ""]
      .filter(Boolean).join(" · ");
    details.classList.toggle("overdue", overdue);
    const button = row.querySelector("button");
    button.disabled = busy || !ready;
    button.setAttribute("aria-label", `Вернуть ${title}, ${item?.inventory_number ?? loan.copy_id}`);
    button.addEventListener("click", () => {
      void changeLoan(`/loans/${loan.id}/return`, {}, `Возврат оформлен: ${title}.`);
    });
    return row;
  }));
  const note = document.querySelector("#loans-note");
  note.hidden = loans.length > 0;
  if (busy) note.textContent = "Обновление выдач…";
  else if (!ready) note.textContent = "Данные о выдачах недоступны.";
  else note.textContent = member.value
    ? "У участника нет открытых выдач."
    : "Выбери участника, чтобы увидеть его выдачи.";
}

function render() {
  member.disabled = busy || !ready;
  search.disabled = busy || !ready;
  renderCatalog();
  renderIssue();
  renderLoans();
}

async function loadData() {
  const memberId = member.value;
  const [catalog, allCopies, available, people, history] = await Promise.all([
    request("/games"),
    request("/copies"),
    request("/copies?available_only=true"),
    request("/members"),
    memberId ? request(`/members/${memberId}/loans`) : Promise.resolve([]),
  ]);
  games = catalog;
  copies = allCopies;
  freeCopies = available;
  loans = history.filter(loan => loan.returned_on === null);
  people.sort((a, b) => a.name.localeCompare(b.name, "ru"));
  const nameCounts = new Map();
  for (const person of people) nameCounts.set(person.name, (nameCounts.get(person.name) ?? 0) + 1);
  member.replaceChildren(new Option("Выбери участника", ""));
  for (const person of people) {
    const label = nameCounts.get(person.name) > 1 ? `${person.name} (№${person.id})` : person.name;
    member.add(new Option(label, person.id));
  }
  member.value = memberId;
  if (!member.value) loans = [];
}

async function refresh(successMessage = "") {
  busy = true;
  retry.hidden = true;
  render();
  try {
    await loadData();
    ready = true;
    showNotice(successMessage);
  } catch (error) {
    ready = false;
    loans = [];
    retry.hidden = false;
    showNotice([successMessage, error.message].filter(Boolean).join(" "), true);
  } finally {
    busy = false;
    render();
  }
}

async function changeLoan(path, payload, successMessage) {
  if (busy || !ready) return;
  busy = true;
  showNotice("");
  render();
  try {
    await request(path, payload);
  } catch (error) {
    busy = false;
    render();
    showNotice(error.message, true);
    return;
  }
  await refresh(successMessage);
}

member.addEventListener("change", () => {
  loans = [];
  void refresh();
});
search.addEventListener("input", renderCatalog);
copy.addEventListener("change", updateIssueButton);
due.addEventListener("change", updateIssueButton);
retry.addEventListener("click", () => void refresh());
document.querySelector("#issue-form").addEventListener("submit", event => {
  event.preventDefault();
  if (issue.disabled) return;
  const title = games.find(game => game.id === selectedGameId).title;
  void changeLoan("/loans", {
    copy_id: Number(copy.value),
    member_id: Number(member.value),
    due_on: due.value,
  }, `Выдача оформлена: ${title}.`);
});

void refresh();
