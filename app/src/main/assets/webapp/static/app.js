// المظهر الفاتح والغامق
document.getElementById("theme").onclick = () => {
  const root = document.documentElement;
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = dark ? "light" : "dark";
  try { localStorage.setItem("theme", root.dataset.theme); } catch (e) {}
};

// الأكل: مجاميع + بحث
const box = document.getElementById("food-search");
if (box) {
  const list = document.getElementById("results"), amount = document.getElementById("amount");
  const picker = document.getElementById("picker"), chips = [...document.querySelectorAll("[data-cat]")];
  let picked, timer, cat = "", latest = 0;
  const counted = f => f.unit === "serving" || f.unit === "piece";
  const per = f => f.unit === "serving" ? "للحصة" : f.unit === "piece" ? "للواحدة" : "لكل 100 " + (f.unit === "ml" ? "مل" : "جم");
  const preview = () => {
    document.getElementById("preview").textContent = picked && amount.value
      ? Math.round(picked.kcal * amount.value / (counted(picked) ? 1 : 100)) + " سعر" : "";
  };
  amount.addEventListener("input", preview);
  const search = async () => {
    const mine = ++latest;
    if (!box.value.trim() && !cat) { list.replaceChildren(); return; }
    const res = await fetch("/api/foods?" + new URLSearchParams({ q: box.value, cat }));
    const items = await res.json();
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
        amount.placeholder = { g: "كام جرام؟", ml: "كام ملّي؟", serving: "كام حصة؟", piece: "كام واحدة؟" }[f.unit];
        picker.hidden = false; preview(); amount.focus();
        picker.scrollIntoView({ block: "nearest" });
      };
      li.append(b); return li;
    }));
    if (!items.length) list.textContent = "مفيش نتايج، تقدر تضيفها بنفسك من تحت.";
  };
  box.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(search, 250); });
  chips.forEach(c => c.onclick = () => {
    cat = cat === c.dataset.cat ? "" : c.dataset.cat;
    chips.forEach(x => x.setAttribute("aria-pressed", x.dataset.cat === cat));
    search();
  });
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

const tryReminder = document.getElementById("test-reminder");
if (tryReminder && window.AndroidApp) tryReminder.onclick = () => window.AndroidApp.testReminder();

if (notify) notify.onclick = async () => {
  if (!("Notification" in window)) { notify.textContent = "المتصفح مش بيدعم الإشعارات"; return; }
  const ok = await Notification.requestPermission();
  notify.textContent = ok === "granted" ? "الإشعار متفعل" : "الإشعار مرفوض";
};
const at = document.body.dataset.reminder;
if (at && !window.AndroidApp && "Notification" in window) setInterval(() => {
  const now = new Date(), day = now.toDateString();
  const hm = String(now.getHours()).padStart(2, "0") + ":" + String(now.getMinutes()).padStart(2, "0");
  let last; try { last = localStorage.getItem("reminded"); } catch (e) {}
  if (hm === at && last !== day && Notification.permission === "granted") {
    new Notification("Glow Up", { body: "أكلت إيه النهارده؟ سجل أكلك ومايتك وخطواتك." });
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
