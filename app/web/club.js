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
const memberForm = document.querySelector("#member-form");
const memberFields = document.querySelector("#member-fields");
const memberName = document.querySelector("#member-name");
const copyForm = document.querySelector("#copy-form");
const copyFields = document.querySelector("#copy-fields");
const copyGame = document.querySelector("#copy-game");
const inventoryNumber = document.querySelector("#inventory-number");
const memberFilters = document.querySelector("#member-filters");
const catalogFilters = document.querySelector("#catalog-filters");
const loanCount = document.querySelector("#loan-count");
const reserve = document.querySelector("#reserve");
const reservationsList = document.querySelector("#reservations");
const actionTemplate = document.querySelector("#action-row");

let games = [];
let catalogGames = [];
let copies = [];
let freeCopies = [];
let loans = [];
let peopleById = new Map();
let reservations = [];
let overdueLoans = [];
let selectedGameId = null;
let focusedMemberId = "";
let ready = false;
let busy = false;
let memberQuery = "";
let catalogQuery = "";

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

async function request(path, payload, method = "POST") {
  const options = payload === undefined ? {} : {
    method,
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

function memberLabel(id) {
  const person = peopleById.get(id);
  return person ? `${person.name} · №${id}` : `Участник №${id}`;
}

function actionRow(title, detail, label, onClick) {
  const row = actionTemplate.content.cloneNode(true);
  row.querySelector("strong").textContent = title;
  row.querySelector("small").textContent = detail;
  const button = row.querySelector("button");
  button.textContent = label;
  button.disabled = busy || !ready;
  button.addEventListener("click", onClick);
  return row;
}

async function openGame(gameId) {
  selectedGameId = gameId;
  await refresh();
}

async function openMember(memberId) {
  focusedMemberId = String(memberId);
  await refresh();
}

function renderAttention() {
  const note = document.querySelector("#attention-note");
  const groups = document.querySelector("#attention-groups");
  note.hidden = ready;
  note.textContent = busy ? "Загрузка сводки…" : "Сводка недоступна.";
  groups.hidden = !ready;

  const overdueRows = overdueLoans.map(loan => actionRow(
    loan.game_title,
    `${memberLabel(loan.member_id)} · ${loan.inventory_number} · до ${dates.format(new Date(loan.due_on))}`,
    "К возврату",
    async () => {
      await openMember(loan.member_id);
      if (ready) {
        const row = document.getElementById(`loan-${loan.id}`);
        (row?.querySelector("input") ?? document.querySelector("#loans-heading")).focus();
      }
    },
  ));
  const maintenanceRows = copies.filter(item => item.status === "maintenance").map(item => {
    const title = games.find(game => game.id === item.game_id)?.title ?? `Экземпляр №${item.id}`;
    return actionRow(title, item.inventory_number, "Вернуть в оборот", () => {
      void changeData(
        `/copies/${item.id}`, { status: "usable" },
        () => `${title} · ${item.inventory_number} снова в обороте.`, "PATCH",
      );
    });
  });
  const queueRows = games.filter(game => game.free_copies > 0 && game.queue_length > 0)
    .map(game => actionRow(
      game.title, `Свободно: ${game.free_copies} · В очереди: ${game.queue_length}`,
      "К очереди",
      async () => {
        await openGame(game.id);
        if (ready) document.querySelector("#queue-heading").focus();
      },
    ));

  for (const [selector, rows, emptyMessage] of [
    ["#attention-overdue", overdueRows, "Просрочек нет."],
    ["#attention-maintenance", maintenanceRows, "Нет экземпляров на обслуживании."],
    ["#attention-queues", queueRows, "Нет очередей со свободными экземплярами."],
  ]) {
    const list = document.querySelector(selector);
    if (rows.length) {
      list.replaceChildren(...rows);
    } else {
      const empty = document.createElement("li");
      empty.className = "muted";
      empty.textContent = emptyMessage;
      list.replaceChildren(empty);
    }
  }
}

function renderCatalog() {
  const query = search.value.trim().toLocaleLowerCase("ru");
  const visibleGames = catalogGames.filter(game => game.title.toLocaleLowerCase("ru").includes(query));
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
    button.addEventListener("click", async () => {
      if (game.id !== selectedGameId) await openGame(game.id);
      if (ready) gamesList.querySelector('[aria-pressed="true"]')?.focus();
    });
    return row;
  }));
  const note = document.querySelector("#catalog-note");
  note.hidden = visibleGames.length > 0;
  note.textContent = ready ? "Игры не найдены." : "Каталог пока недоступен.";
}

function renderQueue() {
  const game = games.find(item => item.id === selectedGameId);
  const caption = document.querySelector("#queue-game");
  const note = document.querySelector("#queue-note");
  const hint = document.querySelector("#reserve-hint");
  caption.textContent = game?.title ?? "";
  caption.hidden = !game;
  note.hidden = ready && !busy && reservations.length > 0;
  if (!game) note.textContent = "Выбери игру в каталоге.";
  else if (busy) note.textContent = "Обновление очереди…";
  else if (!ready) note.textContent = "Очередь недоступна.";
  else note.textContent = "Очередь пуста.";

  reservationsList.replaceChildren(...(busy || !ready ? [] : reservations.map((reservation, index) => {
    const name = memberLabel(reservation.member_id);
    const row = actionRow(`${index + 1}. ${name}`, "", "Отменить бронь", () => {
      void changeData(`/reservations/${reservation.id}/cancel`, {},
        () => `Бронь отменена: ${game.title} · ${name}.`);
    });
    if (index === 0 && game.free_copies > 0) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = "К выдаче";
      button.addEventListener("click", async () => {
        await openMember(reservation.member_id);
        if (ready) (copy.disabled ? document.querySelector("#issue-heading") : copy).focus();
      });
      row.querySelector(".row-actions").prepend(button);
    }
    return row;
  })));

  const alreadyQueued = reservations.some(item => String(item.member_id) === member.value);
  reserve.disabled = busy || !ready || !game || !member.value || alreadyQueued;
  hint.textContent = "";
  if (game && ready && !busy) {
    if (!member.value) hint.textContent = "Выбери участника клуба, чтобы добавить его в очередь.";
    else if (alreadyQueued) hint.textContent = "У выбранного участника уже есть активная бронь.";
  }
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
  document.querySelector("#issue-hint").textContent = reservations.length && !busy && ready
    ? `Первый в очереди: ${memberLabel(reservations[0].member_id)}.`
    : "";
  updateIssueButton();
}

function updateIssueButton() {
  const first = reservations[0];
  issue.disabled = busy || !ready || !member.value || !copy.value || !due.value
    || Boolean(first && String(first.member_id) !== member.value);
}

function renderLoans() {
  const markedDamaged = new Set([...loansList.querySelectorAll("input:checked")]
    .map(input => input.closest("li").id));
  loansList.replaceChildren(...loans.map(loan => {
    const row = loanTemplate.content.cloneNode(true);
    const item = copies.find(entry => entry.id === loan.copy_id);
    const game = games.find(entry => entry.id === item?.game_id);
    const title = game?.title ?? `Экземпляр №${loan.copy_id}`;
    const entry = row.querySelector("li");
    entry.id = `loan-${loan.id}`;
    const damaged = row.querySelector("input");
    damaged.checked = markedDamaged.has(entry.id);
    damaged.disabled = busy || !ready;
    damaged.setAttribute("aria-label", `Повреждён: ${title}, ${item?.inventory_number ?? loan.copy_id}`);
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
      const isDamaged = damaged.checked;
      void changeData(`/loans/${loan.id}/return`, { damaged: isDamaged }, () => isDamaged
        ? `Возврат оформлен: ${title}. Экземпляр на обслуживании.`
        : `Возврат оформлен: ${title}.`);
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
  for (const form of [memberFilters, catalogFilters]) {
    form.querySelector("fieldset").disabled = busy || !ready;
  }
  memberFields.disabled = busy || !ready;
  copyFields.disabled = busy || !ready || !games.length;
  renderAttention();
  renderCatalog();
  renderQueue();
  renderIssue();
  renderLoans();
}

async function loadData() {
  const memberId = focusedMemberId || member.value;
  const gameId = selectedGameId;
  const [catalog, filteredGames, allCopies, available, people, filteredPeople, history,
    queue, overdue] = await Promise.all([
    request("/games"),
    catalogQuery ? request(`/games?${catalogQuery}`) : Promise.resolve(null),
    request("/copies"),
    request("/copies?available_only=true"),
    request("/members"),
    memberQuery ? request(`/members?${memberQuery}`) : Promise.resolve(null),
    memberId ? request(`/members/${memberId}/loans`) : Promise.resolve([]),
    gameId ? request(`/games/${gameId}/queue`) : Promise.resolve([]),
    request("/reports/overdue"),
  ]);
  games = catalog;
  catalogGames = filteredGames ?? games;
  copies = allCopies;
  freeCopies = available;
  reservations = queue;
  overdueLoans = overdue;
  loans = history.filter(loan => loan.returned_on === null);
  peopleById = new Map(people.map(person => [person.id, person]));
  const visiblePeople = filteredPeople ?? people;
  visiblePeople.sort((a, b) => a.name.localeCompare(b.name, "ru") || a.id - b.id);
  member.replaceChildren(new Option(visiblePeople.length ? "Выбери участника" : "Участники не найдены", ""));
  for (const person of visiblePeople) {
    member.add(new Option(memberLabel(person.id), person.id));
  }
  if (focusedMemberId && peopleById.has(Number(focusedMemberId))
    && !visiblePeople.some(person => String(person.id) === focusedMemberId)) {
    member.add(new Option(`${memberLabel(Number(focusedMemberId))} · вне фильтра`, focusedMemberId));
  }
  member.value = memberId;
  if (!member.value) {
    member.value = "";
    loans = [];
  }

  const copyGameId = copyGame.value;
  copyGame.replaceChildren(new Option(games.length ? "Выбери игру" : "Каталог пуст", ""));
  for (const game of [...games].sort((a, b) => a.title.localeCompare(b.title, "ru"))) {
    copyGame.add(new Option(game.title, game.id));
  }
  copyGame.value = games.some(game => String(game.id) === copyGameId) ? copyGameId : "";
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

async function changeData(path, payload, onSuccess, method) {
  if (busy || !ready) return;
  busy = true;
  showNotice("");
  render();
  let result;
  try {
    result = await request(path, payload, method);
  } catch (error) {
    busy = false;
    render();
    showNotice(error.message, true);
    return;
  }
  await refresh(onSuccess(result));
}

member.addEventListener("change", () => {
  focusedMemberId = "";
  loans = [];
  void refresh();
});
for (const form of [memberFilters, catalogFilters]) {
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (busy || !ready) return;
    const params = new URLSearchParams();
    for (const [name, value] of new FormData(form)) {
      if (value !== "") params.set(name, value);
    }
    if (form === memberFilters) {
      focusedMemberId = "";
      if (params.has(loanCount.name)) params.set(loanCount.name, String(loanCount.valueAsNumber));
      memberQuery = params.toString();
    } else {
      catalogQuery = params.toString();
    }
    void refresh();
  });
  form.addEventListener("reset", () => {
    if (busy || !ready) return;
    if (form === memberFilters) {
      focusedMemberId = "";
      memberQuery = "";
    } else {
      catalogQuery = "";
    }
    void refresh();
  });
}
search.addEventListener("input", renderCatalog);
copy.addEventListener("change", updateIssueButton);
due.addEventListener("change", updateIssueButton);
retry.addEventListener("click", () => void refresh());
reserve.addEventListener("click", () => {
  if (reserve.disabled) return;
  const game = games.find(item => item.id === selectedGameId);
  const name = memberLabel(Number(member.value));
  void changeData("/reservations", {
    game_id: game.id,
    member_id: Number(member.value),
  }, () => `Бронь добавлена: ${game.title} · ${name}.`);
});
document.querySelector("#issue-form").addEventListener("submit", event => {
  event.preventDefault();
  if (issue.disabled) return;
  const title = games.find(game => game.id === selectedGameId).title;
  void changeData("/loans", {
    copy_id: Number(copy.value),
    member_id: Number(member.value),
    due_on: due.value,
  }, () => `Выдача оформлена: ${title}.`);
});

memberForm.addEventListener("submit", event => {
  event.preventDefault();
  void changeData("/members", { name: memberName.value.trim() }, person => {
    memberForm.reset();
    return `Участник добавлен: ${person.name} · №${person.id}.`;
  });
});

copyForm.addEventListener("submit", event => {
  event.preventDefault();
  const title = copyGame.selectedOptions[0].textContent;
  void changeData("/copies", {
    game_id: Number(copyGame.value),
    inventory_number: inventoryNumber.value.trim(),
  }, item => {
    inventoryNumber.value = "";
    return `Экземпляр добавлен: ${title} · ${item.inventory_number}.`;
  });
});

void refresh();
