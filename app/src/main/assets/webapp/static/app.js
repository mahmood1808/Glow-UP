// المظهر الفاتح والغامق
document.getElementById("theme").onclick = () => {
  const root = document.documentElement;
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = dark ? "light" : "dark";
  try { localStorage.setItem("theme", root.dataset.theme); } catch (e) {}
};

// قوايم الاختيار بشكل التطبيق بدل قايمة النظام. الـ select الأصلي بيفضل هو اللي بيتبعت
const enhanceSelect = select => {
  if (select.classList.contains("native-select")) return;
  const label = select.closest("label");
  const title = select.getAttribute("aria-label") || (label ? label.firstChild.textContent.trim() : "اختار");
  const trigger = document.createElement("button"), value = document.createElement("span");
  trigger.type = "button";
  trigger.className = "select";
  trigger.setAttribute("aria-haspopup", "dialog");
  const refresh = () => {
    value.textContent = select.selectedOptions[0].textContent;
    trigger.setAttribute("aria-label", `${title}: ${value.textContent}`);
  };
  trigger.append(value);
  trigger.insertAdjacentHTML("beforeend", '<svg class="ic" aria-hidden="true"><use href="#i-down"/></svg>');
  select.before(trigger);
  select.classList.add("native-select");
  select.tabIndex = -1;
  select.setAttribute("aria-hidden", "true");
  select.addEventListener("change", refresh);
  refresh();
  trigger.onclick = () => {
    const sheet = document.createElement("dialog"), head = document.createElement("div");
    const heading = document.createElement("h2"), close = document.createElement("button");
    const body = document.createElement("div");
    sheet.className = "sheet";
    head.className = "sheet-head";
    body.className = "sheet-list";
    heading.textContent = title;
    close.type = "button";
    close.className = "link";
    close.textContent = "إغلاق";
    close.onclick = () => sheet.close();
    head.append(heading, close);
    let group = null;
    [...select.options].forEach(option => {
      const parent = option.parentElement;
      if (parent.tagName === "OPTGROUP" && parent !== group) {
        group = parent;
        const h = document.createElement("h3");
        h.textContent = parent.label;
        body.append(h);
      }
      const item = document.createElement("button"), text = document.createElement("span");
      item.type = "button";
      text.textContent = option.textContent;
      item.setAttribute("aria-pressed", option.selected);
      item.append(text);
      item.insertAdjacentHTML("beforeend", '<svg class="ic" aria-hidden="true"><use href="#i-tick"/></svg>');
      item.onclick = () => {
        select.value = option.value;
        select.dispatchEvent(new Event("change", { bubbles: true }));
        sheet.close();
      };
      body.append(item);
    });
    sheet.append(head, body);
    // ضغطة على الخلفية تقفل
    sheet.onclick = e => { if (e.target === sheet) sheet.close(); };
    sheet.onclose = () => { sheet.remove(); trigger.focus({ preventScroll: true }); };
    document.body.append(sheet);
    sheet.showModal();
    const current = body.querySelector("[aria-pressed=true]");
    if (current) { current.focus({ preventScroll: true }); current.scrollIntoView({ block: "nearest" }); }
  };
};
if (window.HTMLDialogElement) document.querySelectorAll("select").forEach(enhanceSelect);

// خانة الكمية في التمارين بتقول المطلوب
const exercise = document.querySelector("select[name=name]");
if (exercise) {
  const field = exercise.form.querySelector("[name=amount]");
  const hint = () => field.placeholder = exercise.selectedOptions[0].parentElement.label === "بالعدّة" ? "كام عدّة؟" : "كام دقيقة؟";
  exercise.addEventListener("change", hint);
  hint();
}

// الأكل: مجاميع + بحث
const box = document.getElementById("food-search");
if (box) {
  const list = document.getElementById("results"), amount = document.getElementById("amount");
  const picker = document.getElementById("picker"), chips = [...document.querySelectorAll("[data-cat]")];
  let picked, timer, latest = 0, controller, panelOpen = false;
  const cats = new Set();
  const panel = document.getElementById("cat-panel"), filterBtn = document.getElementById("filter-btn");
  const filterCount = document.getElementById("filter-count"), active = document.getElementById("active-cats");
  const counted = f => ["serving", "piece", "spoon"].includes(f.unit);
  const per = f => ({ serving: "للحصة", piece: "للواحدة", spoon: "للمعلقة", ml: "لكل 100 مل" })[f.unit] || "لكل 100 جم";
  const sweet = document.getElementById("sweet"), spoons = document.getElementById("spoons");
  const preview = () => {
    let text = "";
    if (picked && amount.value) {
      const drink = picked.kcal * amount.value / (counted(picked) ? 1 : 100);
      const chosen = sweet.querySelector("input[type=radio]:checked");
      const extra = picked.sweet ? chosen.dataset.kcal * (Number(spoons.value) || 0) : 0;
      text = Math.round(drink + extra) + " سعر" + (extra ? `، منهم ${Math.round(extra)} تحلية` : "");
    }
    document.getElementById("preview").textContent = text;
  };
  amount.addEventListener("input", preview);
  sweet.addEventListener("input", preview);
  sweet.querySelectorAll("[data-step]").forEach(b => b.onclick = () => {
    spoons.value = Math.min(10, Math.max(0, (Number(spoons.value) || 0) + Number(b.dataset.step)));
    preview();
  });
  // التصنيفات ظاهرة بس لما مفيش كتابة ولا فلتر، أو لما تدوس زرار الفلتر
  const layout = () => {
    const typing = box.value.trim().length > 0;
    panel.hidden = !(panelOpen || (!typing && !cats.size));
    filterBtn.setAttribute("aria-expanded", String(!panel.hidden && panelOpen));
    filterCount.hidden = !cats.size; filterCount.textContent = cats.size;
    chips.forEach(x => x.setAttribute("aria-pressed", cats.has(x.dataset.cat)));
    active.hidden = !cats.size;
    active.replaceChildren(...[...cats].map(name => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "tag"; b.textContent = name + " ×";
      b.setAttribute("aria-label", "شيل تصنيف " + name);
      b.onclick = () => { cats.delete(name); layout(); search(); };
      return b;
    }));
  };
  const search = async () => {
    const mine = ++latest;
    layout();
    if (!box.value.trim() && !cats.size) { list.replaceChildren(); return; }
    if (controller) controller.abort();
    controller = new AbortController();
    const params = new URLSearchParams({ q: box.value });
    cats.forEach(c => params.append("cat", c));
    let items;
    try {
      items = await (await fetch("/api/foods?" + params, { signal: controller.signal })).json();
    } catch (err) { return; }
    if (mine !== latest) return;
    list.replaceChildren(...items.map(f => {
      const li = document.createElement("li"), b = document.createElement("button");
      const name = document.createElement("span"), info = document.createElement("small");
      b.type = "button";
      name.textContent = f.name;
      info.textContent = `${Math.round(f.kcal)} سعر ${per(f)}`;
      b.append(name, info);
      b.onclick = () => {
        picked = f;
        document.getElementById("food-id").value = f.id;
        document.getElementById("picked").textContent = f.name;
        amount.value = counted(f) ? 1 : "";
        amount.placeholder = { g: "كام جرام؟", ml: "كام ملّي؟", serving: "كام حصة؟", piece: "كام واحدة؟", spoon: "كام معلقة صغيرة؟" }[f.unit];
        sweet.hidden = !f.sweet;
        spoons.value = 0;
        picker.hidden = false; preview(); amount.focus();
        picker.scrollIntoView({ block: "nearest" });
      };
      li.append(b); return li;
    }));
    if (!items.length) list.textContent = "مفيش نتايج. جرّب كلمة تانية أو شيل الفلتر، أو ضيفها بنفسك من تحت.";
  };
  box.addEventListener("input", () => {
    if (box.value.trim()) panelOpen = false;
    layout();
    clearTimeout(timer); timer = setTimeout(search, 120);
  });
  filterBtn.onclick = () => { panelOpen = !panelOpen; layout(); };
  // دوسة التصنيف مش بتقفل الكيبورد ولا بتاخد التركيز من خانة البحث
  chips.forEach(c => {
    c.addEventListener("pointerdown", e => e.preventDefault());
    c.onclick = () => {
      cats.has(c.dataset.cat) ? cats.delete(c.dataset.cat) : cats.add(c.dataset.cat);
      if (box.value.trim()) panelOpen = false;
      search();
    };
  });
  box.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); clearTimeout(timer); search(); } });
  layout();
}

// تذكير: بيشتغل طول ما الصفحة مفتوحة
const notify = document.getElementById("notify");
// جوه تطبيق أندرويد التذكير بيتعمل من النظام نفسه
if (window.AndroidApp) {
  window.AndroidApp.setReminder(document.body.dataset.reminder || "");
  if (notify) notify.hidden = true;
}
// عد الخطوات: الخدمة في أندرويد
const wantSteps = document.body.dataset.steps;
if (window.AndroidApp && wantSteps) {
  window.AndroidApp.setStepCounter(wantSteps === "on");
  const status = document.getElementById("steps-status"), allow = document.getElementById("steps-allow");
  if (status) {
    const messages = {
      ok: "العد شغال.", nosensor: "الموبايل ده مفيهوش حساس خطوات، فسجلها بإيدك.",
      permission: "محتاج تسمح للتطبيق يقرأ النشاط البدني. لو الزرار ما عملش حاجة، فعلها من إعدادات الموبايل ثم التطبيقات ثم Glow Up ثم الأذونات."
    };
    const show = () => {
      const s = window.AndroidApp.stepStatus();
      status.textContent = messages[s] || "";
      allow.hidden = s !== "permission";
    };
    allow.onclick = () => window.AndroidApp.askSteps();
    window.addEventListener("focus", show);
    document.addEventListener("steps-changed", show);
    show();
  }
}

// جوه التطبيق المتصفح مش بينزل ملفات، فبنسلمها لأندرويد يحفظها
if (window.AndroidApp) document.querySelectorAll("form[data-save]").forEach(form => form.onsubmit = async e => {
  e.preventDefault();
  const post = form.method === "post";
  const res = await fetch(form.getAttribute("action"), post ? { method: "POST", body: new FormData(form) } : {});
  const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "");
  if (res.ok && name) window.AndroidApp.saveFile(name[1], await res.text());
  else location.reload();
});

// التنبيه الذكي في المتصفح: السيرفر بيقول الناقص
const smartReminder = async () => {
  const res = await fetch("/api/reminder");
  return res.ok && !res.redirected ? res.json() : null;
};
const popup = message => {
  if (!("Notification" in window) || Notification.permission !== "granted") return false;
  try { new Notification(message.title, { body: message.lines.join("\n") }); } catch (e) { return false; }
  return true;
};
const tryReminder = document.getElementById("test-reminder");
if (tryReminder) tryReminder.onclick = async () => {
  if (window.AndroidApp) { window.AndroidApp.testReminder(); return; }
  if ("Notification" in window && Notification.permission === "default") await Notification.requestPermission();
  const out = document.getElementById("reminder-preview"), message = await smartReminder();
  if (!message) out.textContent = "مقدرناش نجيب التنبيه، حدث الصفحة";
  else if (!message.lines.length) out.textContent = "مفيش حاجة ناقصة، فمفيش تنبيه";
  else {
    const shown = popup(message);
    out.textContent = [shown ? message.title : message.title + " (إشعارات المتصفح مش متفعلة)", ...message.lines].join("\n");
  }
};

if (notify) notify.onclick = async () => {
  if (!("Notification" in window)) { notify.textContent = "المتصفح مش بيدعم الإشعارات"; return; }
  const ok = await Notification.requestPermission();
  notify.textContent = ok === "granted" ? "الإشعار متفعل" : "الإشعار مرفوض";
};
const at = document.body.dataset.reminder;
if (at && !window.AndroidApp && "Notification" in window) setInterval(async () => {
  const now = new Date(), day = now.toDateString();
  const hm = String(now.getHours()).padStart(2, "0") + ":" + String(now.getMinutes()).padStart(2, "0");
  let last; try { last = localStorage.getItem("reminded"); } catch (e) {}
  if (hm === at && last !== day && Notification.permission === "granted") {
    const message = await smartReminder();
    if (!message) return;                       // نحاول تاني في نفس الدقيقة
    if (message.lines.length) popup(message);
    try { localStorage.setItem("reminded", day); } catch (e) {}
  }
}, 20000);

// الإحصائيات
const raw = document.getElementById("chart-data");
if (raw) {
  const all = JSON.parse(raw.textContent);
  const H = 190, L = 38, R = 8, T = 10, B = 165;
  const nice = v => Math.abs(v) >= 1000 ? +(v / 1000).toFixed(1) + "k" : +v.toFixed(1);
  const draw = (el, data) => {
    const { key } = el.dataset, line = key === "weight", target = Number(el.dataset.target) || null;
    const low = Number(el.dataset.low), high = Number(el.dataset.high);
    const pts = data.map((d, i) => [i, d[key]]).filter(p => p[1] !== null);
    if (!pts.length) { el.textContent = "لسه مفيش بيانات"; return; }
    const vals = pts.map(p => p[1]);
    const lo = line ? Math.floor(Math.min(...vals) - 0.5) : 0;
    let hi = line ? Math.ceil(Math.max(...vals) + 0.5) : Math.max(...vals, target || 0, high || 0) * 1.1 || 1;
    if (!line) { const unit = 10 ** Math.floor(Math.log10(hi / 3)); hi = Math.ceil(hi / 3 / unit * 2) / 2 * unit * 3; }
    const W = Math.max(el.clientWidth, 280);
    const step = (W - L - R) / data.length;
    const x = i => L + step * (i + 0.5), y = v => B - (v - lo) / (hi - lo) * (B - T);
    let s = "";
    for (let k = 0; k <= 3; k++) {
      const v = lo + (hi - lo) * k / 3;
      s += `<line class="grid-line" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text x="0" y="${y(v) + 4}">${nice(v)}</text>`;
    }
    if (low) s += `<rect class="band" x="${L}" y="${y(high)}" width="${W - L - R}" height="${y(low) - y(high)}"/>`;
    const tip = (i, v) => `<title>${data[i].date} : ${v}</title>`;
    if (line) {
      // متوسط آخر 7 أيام تقويمية، محسوب من كل البيانات
      const offset = all.length - data.length;
      const avg = pts.map(([i]) => {
        const w = all.slice(Math.max(0, i + offset - 6), i + offset + 1).map(d => d.weight).filter(v => v !== null);
        return [i, w.reduce((a, b) => a + b, 0) / w.length];
      });
      const path = p => p.map(([i, v], n) => (n ? "L" : "M") + x(i) + " " + y(v)).join("");
      s += `<defs><linearGradient id="fade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="stop-a"/><stop offset="1" class="stop-b"/></linearGradient></defs>`;
      s += `<path fill="url(#fade)" d="${path(avg)}L${x(avg[avg.length - 1][0])} ${B}L${x(avg[0][0])} ${B}Z"/><path class="trend" d="${path(avg)}"/>`;
      for (const [i, v] of pts) s += `<circle class="dot" cx="${x(i)}" cy="${y(v)}" r="3">${tip(i, v)}</circle>`;
    } else {
      const wdt = Math.min(step * 0.64, 26);
      for (const [i, v] of pts) {
        const cls = key === "food" ? data[i].status : (v >= target ? key : "dim " + key);
        s += `<rect class="bar ${cls}" x="${x(i) - wdt / 2}" y="${y(v)}" width="${wdt}" height="${Math.max(B - y(v), 0)}" rx="${Math.min(3, wdt / 2)}">${tip(i, v)}</rect>`;
      }
      if (target && !low) s += `<line class="target" x1="${L}" x2="${W - R}" y1="${y(target)}" y2="${y(target)}"/><text class="goal" x="${W - R}" y="${y(target) - 4}" text-anchor="end">${nice(target)}</text>`;
    }
    const every = Math.ceil(data.length / Math.max(3, Math.floor(W / 65)));
    data.forEach((d, i) => { if ((data.length - 1 - i) % every === 0) s += `<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${d.date.slice(3)}/${d.date.slice(0, 2)}</text>`; });
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img">${s}</svg>`;
  };
  const show = n => {
    range = n;
    const data = all.slice(-n);
    document.querySelectorAll("[data-panel]").forEach(p => p.hidden = Number(p.dataset.panel) !== n);
    document.querySelectorAll("[data-range]").forEach(b => b.setAttribute("aria-pressed", Number(b.dataset.range) === n));
    document.querySelectorAll(".chart").forEach(el => draw(el, data));
    document.getElementById("calendar").replaceChildren(...data.map(d => {
      const c = document.createElement("span");
      c.className = d.trained ? "yes" : ""; c.textContent = Number(d.date.slice(3)); c.title = d.date + (d.trained ? " : اتمرنت" : "");
      return c;
    }));
  };
  // خط التوقع: متوسط 7 أيام للي فات، ومتقطع للي جاي
  const projection = () => {
    const el = document.getElementById("projection");
    if (!el) return;
    const past = all.map((d, i) => {
      const w = all.slice(Math.max(0, i - 6), i + 1).map(x => x.weight).filter(v => v !== null);
      return w.length ? [i - all.length + 1, w.reduce((a, b) => a + b, 0) / w.length] : null;
    }).filter(Boolean);
    const now = Number(el.dataset.now), next = [[0, now], [7, Number(el.dataset.week)], [30, Number(el.dataset.month)]];
    const pts = past.concat(next), vals = pts.map(p => p[1]);
    const W = Math.max(el.clientWidth, 280), H = 150, first = Math.min(...pts.map(p => p[0]), -7);
    const lo = Math.min(...vals) - 0.4, hi = Math.max(...vals) + 0.4;
    const x = d => 12 + (d - first) / (30 - first) * (W - 24), y = v => 12 + (hi - v) / (hi - lo) * 105;
    const path = p => p.map(([d, v], n) => (n ? "L" : "M") + x(d) + " " + y(v)).join("");
    let s = `<line class="today-line" x1="${x(0)}" x2="${x(0)}" y1="6" y2="125"/>`;
    if (past.length) s += `<path class="trend" d="${path(past.slice(0, -1).concat([[0, now]]))}"/>`;
    s += `<path class="future" d="${path(next)}"/>`;
    for (const [d, v] of next) s += `<circle class="mark" cx="${x(d)}" cy="${y(v)}" r="4.5"/>`;
    s += `<text x="${x(0)}" y="143" text-anchor="middle">النهارده</text><text x="${x(30)}" y="143" text-anchor="end">بعد شهر</text>`;
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="رسم توقع الوزن">${s}</svg>`;
  };
  let range = 7, resize;
  addEventListener("resize", () => { clearTimeout(resize); resize = setTimeout(() => { show(range); projection(); }, 200); });
  projection();
  document.querySelectorAll("[data-range]").forEach(b => b.onclick = () => show(Number(b.dataset.range)));
  show(7);
}

// ---------- الأكل: إضافة من غير ما الصفحة تتحدث ----------
let currentSlot = "";
const toast = document.getElementById("toast");
let toastTimer;
let say = text => {
  if (!text || !toast) return;
  (document.querySelector("dialog[open]") || document.body).append(toast);
  toast.textContent = text;
  toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.hidden = true, 2600);
};

// فتح شاشة الإضافة للوجبة المطلوبة
const addSheet = document.getElementById("add-sheet");
if (addSheet && addSheet.showModal) {
  document.addEventListener("click", e => {
    const open = e.target.closest("[data-slot]");
    if (!open) return;
    currentSlot = open.dataset.slot;
    document.getElementById("add-title").textContent = "ضيف على " + open.dataset.name;
    addSheet.showModal();
    document.getElementById("food-search").focus({ preventScroll: true });
  });
  document.getElementById("add-close").onclick = () => addSheet.close();
  addSheet.addEventListener("click", e => { if (e.target === addSheet) addSheet.close(); });
  addSheet.addEventListener("close", () => { if (toast) { document.body.append(toast); toast.hidden = true; } });
}


// قسم التمرين: وضع (جيم/بيت/رياضة) + تصنيفات + بحث + شيت التسجيل
const browser = document.getElementById("browser");
if (browser) {
  const box = document.getElementById("ex-search"), list = document.getElementById("ex-results");
  const pills = document.getElementById("ex-groups"), sheet = document.getElementById("ex-sheet");
  const modeBtns = [...browser.querySelectorAll("[data-mode]")];
  const weight = Number(browser.dataset.weight) || 70;
  let mode = "gym", picked, timer, latest = 0, controller, cache = {};
  const groups = new Set();
  try { const saved = localStorage.getItem("wmode"); if (["gym", "home", "sport"].includes(saved)) mode = saved; } catch (e) {}
  const levelClass = { "مبتدئ": "lv1", "متوسط": "lv2", "متقدم": "lv3" };
  const sel = id => document.getElementById(id);

  const renderPills = items => {
    pills.replaceChildren(...items.map(g => {
      const b = document.createElement("button");
      b.type = "button"; b.dataset.group = g.name;
      b.setAttribute("aria-pressed", groups.has(g.name));
      b.textContent = g.name; const n = document.createElement("small"); n.textContent = g.count; b.append(n);
      b.addEventListener("pointerdown", e => e.preventDefault());
      b.onclick = () => { groups.has(g.name) ? groups.delete(g.name) : groups.add(g.name); search(); };
      return b;
    }));
  };
  const row = f => {
    const li = document.createElement("li"), b = document.createElement("button");
    const name = document.createElement("span"), meta = document.createElement("small"), lv = document.createElement("em");
    b.type = "button"; name.textContent = f.display; name.dir = "auto";
    meta.textContent = [f.display !== f.name ? f.name : "", f.group, f.equipment !== "بدون" ? f.equipment : "", f.kind === "time" ? "بالدقايق" : ""].filter(Boolean).join("، ");
    lv.textContent = f.level; lv.className = levelClass[f.level] || "";
    const left = document.createElement("div"); left.append(name, meta); b.append(left, lv);
    b.onclick = () => open(f);
    li.append(b); return li;
  };
  const search = async (all = false) => {
    const mine = ++latest;
    modeBtns.forEach(m => m.setAttribute("aria-selected", m.dataset.mode === mode && !all));
    if (controller) controller.abort();
    controller = new AbortController();
    const params = new URLSearchParams({ q: box.value, mode: all === true ? "all" : mode });
    if (all !== true) groups.forEach(g => params.append("group", g));
    const browsing = !box.value.trim() && !groups.size;
    if (browsing) params.set("limit", 12);
    let data;
    try { data = await (await fetch("/api/exercises?" + params, { signal: controller.signal })).json(); }
    catch (e) { return; }
    if (mine !== latest) return;
    data.items.forEach(f => cache[f.name] = f);
    if (all !== true) { [...groups].forEach(g => { if (!data.groups.some(x => x.name === g)) groups.delete(g); }); renderPills(data.groups); }
    else pills.replaceChildren();
    list.replaceChildren(...data.items.map(row));
    if (browsing && data.total > data.items.length) {
      const li = document.createElement("li"); li.className = "none";
      li.textContent = `اختار عضلة من فوق أو اكتب اسم تمرين عشان تشوف الباقي (${data.total} تمرين في القسم ده).`;
      list.append(li);
    }
    if (!data.items.length) {
      const li = document.createElement("li"); li.className = "none";
      li.textContent = "مفيش نتايج في القسم ده. ";
      if (all !== true && box.value.trim()) {
        const b = document.createElement("button"); b.type = "button"; b.className = "link"; b.textContent = "دوّر في كل الأقسام";
        b.onclick = () => search(true); li.append(b);
      }
      list.append(li);
    }
  };
  modeBtns.forEach(m => m.onclick = () => {
    mode = m.dataset.mode; groups.clear();
    try { localStorage.setItem("wmode", mode); } catch (e) {}
    search();
  });
  box.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(search, 130); });
  box.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); clearTimeout(timer); search(); } });

  // شيت التمرين
  const preview = () => {
    if (!picked) return;
    const high = sheet.querySelector("input[name=intensity]:checked").value === "high";
    const met = high ? picked.met_high : picked.met;
    let minutes;
    if (picked.kind === "time") minutes = Number(sel("ex-minutes").value) || 0;
    else minutes = (Number(sel("ex-sets").value) || 0) * ((Number(sel("ex-repcount").value) || 0) * picked.secs + (Number(sel("ex-rest").value) || 0)) / 60;
    const kcal = Math.max(met - 1, 0) * weight * minutes / 60;
    sel("ex-preview").textContent = kcal ? `حرق تقديري حوالي ${Math.round(kcal)} سعر في ${Math.round(minutes)} دقيقة` : "";
  };
  const chip = (text, cls) => { const s = document.createElement("span"); s.textContent = text; if (cls) s.className = cls; return s; };
  const open = async f => {
    picked = f; cache[f.name] = f;
    sel("ex-title").textContent = f.display;
    sel("ex-name").value = f.name;
    sel("ex-intensity-label").textContent = f.modes.length === 1 && f.modes[0] === "sport" ? "المجهود" : "الشدة";
    sel("ex-meta").replaceChildren(...[f.display !== f.name && chip(f.name), f.display === f.name && f.english && chip(f.english, "en"), chip(f.muscle), ...f.helpers.slice(0, 3).map(h => chip(h, "aux")),
      f.equipment !== "بدون" && chip(f.equipment), chip(f.level, levelClass[f.level])].filter(Boolean));
    const timeKind = f.kind === "time";
    sel("ex-reps").hidden = timeKind; sel("ex-time").hidden = !timeKind;
    sel("ex-more").hidden = timeKind;
    sel("ex-load").placeholder = f.weighted ? "كجم" : "جسمك";
    sheet.querySelector("input[name=intensity][value=normal]").checked = true;
    sel("ex-how-text").textContent = f.how || ""; sel("ex-mistakes").textContent = f.mistakes ? "غلطات شائعة: " + f.mistakes : "";
    sel("ex-how").hidden = !f.how; sel("ex-how").open = false; sel("ex-routine").open = false;
    const alts = [["أسهل", f.easier], ["أصعب", f.harder]].filter(a => a[1]);
    sel("ex-alts").replaceChildren(...alts.map(([label, n]) => {
      const b = document.createElement("button"); b.type = "button"; b.className = "soft"; b.textContent = `${label}: ${(cache[n] && cache[n].display) || n}`;
      b.onclick = async () => {
        if (!cache[n]) { const r = await (await fetch("/api/exercises?name=" + encodeURIComponent(n))).json(); if (r[0]) cache[n] = r[0]; }
        if (cache[n]) open(cache[n]);
      };
      return b;
    }));
    sel("ex-last").hidden = true;
    preview();
    if (!sheet.open) sheet.showModal();
    try {
      const r = await (await fetch("/api/exercise/last?name=" + encodeURIComponent(f.name))).json();
      if (picked !== f || !r.last.length) return;
      const l = r.last[0];
      if (l.sets) {
        sel("ex-sets").value = l.sets; sel("ex-repcount").value = l.reps; sel("ex-load").value = l.load || "";
      } else if (l.minutes) sel("ex-minutes").value = Math.round(l.minutes);
      const what = l.sets ? `${l.sets} × ${l.reps}${l.load ? " بوزن " + l.load + " كجم" : ""}` : `${Math.round(l.minutes)} دقيقة`;
      sel("ex-last").textContent = `آخر مرة (${l.date.slice(5)}): ${what}` + (r.best_load ? `، أعلى وزن ${r.best_load} كجم` : "");
      sel("ex-last").hidden = false; preview();
    } catch (e) {}
  };
  sheet.addEventListener("input", preview);
  sel("ex-close").onclick = () => sheet.close();
  sheet.addEventListener("click", e => { if (e.target === sheet) sheet.close(); });
  sel("ex-form").addEventListener("ajax-done", () => { sheet.close(); const t = document.getElementById("toast"); if (t) document.body.append(t); });
  document.addEventListener("click", e => {
    const t = e.target.closest("[data-pick]");
    if (!t) return;
    const name = t.dataset.pick;
    (async () => {
      if (!cache[name]) { const r = await (await fetch("/api/exercises?name=" + encodeURIComponent(name))).json(); if (r[0]) cache[name] = r[0]; }
      if (cache[name]) open(cache[name]);
    })();
  });
  search();
}

// تحديث أجزاء الصفحة (data-live) من نتيجة الإرسال بدل ما نعيد تحميل الصفحة كلها
const swapLive = html => {
  const doc = new DOMParser().parseFromString(html, "text/html");
  document.querySelectorAll("[data-live]").forEach(old => {
    const fresh = doc.getElementById(old.id);
    if (!fresh) return;
    const open = [...old.querySelectorAll("details[id][open]")].map(d => d.id);
    open.forEach(id => { const d = fresh.querySelector("#" + CSS.escape(id)); if (d) d.open = true; });
    old.replaceWith(fresh);
    if (window.HTMLDialogElement) fresh.querySelectorAll("select").forEach(enhanceSelect);
  });
  const note = doc.querySelector("main .note[role=status]");
  say(note && note.textContent.trim());
};

document.addEventListener("submit", async e => {
  const form = e.target;
  if (!form.matches || !form.matches("form[data-ajax]")) return;
  e.preventDefault();
  const body = new FormData(form);
  if (form.closest("#add-sheet") && currentSlot) body.set("meal", currentSlot);
  const button = e.submitter;
  if (button) button.disabled = true;
  try {
    const res = await fetch((button && button.getAttribute("formaction")) || form.getAttribute("action"), { method: "POST", body });
    if (!res.ok) throw new Error(res.status);
    swapLive(await res.text());
    form.dispatchEvent(new CustomEvent("ajax-done"));
  } catch (err) {
    form.submit();
  } finally {
    if (button) button.disabled = false;
  }
});

// بعد إضافة صنف: نقفل خانة الكمية ونسيب نتايج البحث عشان تختار اللي بعده
const pickerForm = document.getElementById("picker");
if (pickerForm) pickerForm.addEventListener("ajax-done", () => {
  pickerForm.hidden = true;
  document.getElementById("food-id").value = "";
  document.getElementById("amount").value = "";
  document.getElementById("preview").textContent = "";
  const spoons = document.getElementById("spoons");
  if (spoons) spoons.value = 0;
});
const customForm = document.querySelector("#custom-new form");
if (customForm) customForm.addEventListener("ajax-done", () => {
  customForm.reset();
  customForm.closest("details").open = false;
});

// أي إرسال عادي: نرجع لنفس مكان الصفحة بعد التحديث
document.addEventListener("submit", e => {
  const form = e.target;
  if (e.defaultPrevented || !form.matches || form.hasAttribute("data-ajax") || form.method !== "post") return;
  try { sessionStorage.setItem("scroll", JSON.stringify({ path: location.pathname, y: scrollY })); } catch (err) {}
});
try {
  const saved = JSON.parse(sessionStorage.getItem("scroll") || "null");
  sessionStorage.removeItem("scroll");
  if (saved && saved.path === location.pathname) addEventListener("load", () => scrollTo(0, saved.y));
} catch (err) {}

// ===== إحساس تطبيق: اهتزاز، انتقالات، سحب للتحديث، سحب الشيت =====
const haptic = kind => {
  try {
    if (window.AndroidApp && window.AndroidApp.haptic) window.AndroidApp.haptic(kind);
    else if (navigator.vibrate) navigator.vibrate(kind === "success" ? [8, 40, 8] : kind === "warn" ? 28 : 7);
  } catch (e) {}
};
let lastTick = 0;
document.addEventListener("pointerdown", e => {
  if (e.pointerType === "mouse") return;
  const t = e.target.closest && e.target.closest("button:not(:disabled), a[href], summary, [role=tab]");
  const now = performance.now();
  if (!t || now - lastTick < 70) return;
  lastTick = now;
  haptic(t.matches(".danger, .ghost.danger") ? "warn" : "tick");
}, { passive: true });
const sayOriginal = say;
say = text => { if (text) haptic("success"); sayOriginal(text); };

setTimeout(() => document.body.classList.remove("boot"), 1100);
addEventListener("pageshow", () => document.body.classList.remove("leaving"));
if (!window.CSSViewTransitionRule) document.addEventListener("click", e => {
  const a = e.target.closest && e.target.closest("a[href]");
  if (!a || a.target || e.defaultPrevented || e.metaKey || e.ctrlKey || a.origin !== location.origin
      || a.hasAttribute("download") || (a.getAttribute("href") || "").startsWith("#")) return;
  e.preventDefault();
  document.body.classList.add("leaving");
  setTimeout(() => { location.href = a.href; }, 110);
});

// لون شريط الحالة يتبع المظهر
const bars = () => {
  if (!window.AndroidApp || !window.AndroidApp.setBars) return;
  const root = document.documentElement;
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  window.AndroidApp.setBars(dark ? "#0b1215" : "#12323a");
};
bars();
document.getElementById("theme").addEventListener("click", () => setTimeout(bars, 30));

// الأرقام الكبيرة بتعد لحد قيمتها
document.querySelectorAll("[data-count]").forEach(el => {
  const to = Number(el.dataset.count);
  if (!isFinite(to) || !to || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const start = performance.now();
  const step = now => {
    const k = Math.min((now - start) / 700, 1);
    el.textContent = Math.round(to * (1 - Math.pow(1 - k, 3)));
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
});

// سحب لتحت من أول الصفحة بيحدّث
(() => {
  if (!("ontouchstart" in window)) return;
  const ind = document.createElement("div");
  ind.id = "ptr"; ind.innerHTML = '<svg class="ic" aria-hidden="true"><use href="#i-refresh"/></svg>';
  document.body.append(ind);
  let y0 = null, pull = 0, ready = false;
  addEventListener("touchstart", e => {
    y0 = scrollY <= 0 && !document.querySelector("dialog[open]") && e.touches.length === 1 ? e.touches[0].clientY : null;
    pull = 0; ready = false;
  }, { passive: true });
  addEventListener("touchmove", e => {
    if (y0 === null) return;
    pull = Math.max(0, e.touches[0].clientY - y0);
    if (scrollY > 0 || pull <= 0) { ind.style.opacity = 0; return; }
    const shift = Math.min(pull * 0.5, 80);
    ind.style.transition = "none"; ind.style.opacity = Math.min(pull / 90, 1);
    ind.style.transform = `translateY(${shift - 50}px) rotate(${pull * 2}deg)`;
    if (!ready && pull > 130) { ready = true; haptic("tick"); }
  }, { passive: true });
  addEventListener("touchend", () => {
    if (y0 === null) return;
    y0 = null;
    ind.style.transition = "transform .25s ease, opacity .25s";
    if (ready) { ind.classList.add("spin"); ind.style.opacity = 1; ind.style.transform = "translateY(30px)"; haptic("success"); setTimeout(() => location.reload(), 250); }
    else { ind.style.opacity = 0; ind.style.transform = "translateY(-60px)"; }
  }, { passive: true });
})();

// سحب الشيت لتحت بيقفله
document.querySelectorAll("dialog.sheet").forEach(dlg => {
  const head = dlg.querySelector(".sheet-head");
  if (!head) return;
  let y0 = null, dy = 0, t0 = 0;
  head.addEventListener("touchstart", e => { y0 = e.touches[0].clientY; dy = 0; t0 = Date.now(); dlg.style.transition = "none"; }, { passive: true });
  head.addEventListener("touchmove", e => {
    if (y0 === null) return;
    dy = Math.max(0, e.touches[0].clientY - y0);
    dlg.style.transform = `translateY(${dy}px)`;
  }, { passive: true });
  head.addEventListener("touchend", () => {
    if (y0 === null) return;
    const fast = dy / Math.max(Date.now() - t0, 1) > 0.6;
    y0 = null;
    dlg.style.transition = "transform .22s ease";
    if (dy > 120 || (fast && dy > 40)) {
      dlg.style.transform = "translateY(100%)";
      setTimeout(() => { dlg.close(); dlg.style.transform = ""; dlg.style.transition = ""; }, 200);
    } else {
      dlg.style.transform = "";
      setTimeout(() => { dlg.style.transition = ""; }, 240);
    }
  });
});
