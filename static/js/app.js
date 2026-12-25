/* Student Expense & Budget Tracker - Vanilla JavaScript */
(function () {
  "use strict";

  const reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const CSRF_TOKEN = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";

  // -------------------------------------------------------------------------
  // Theme Handling (System / Light / Dark)
  // -------------------------------------------------------------------------
  function resolveTheme(mode) {
    if (mode === "light" || mode === "dark") return mode;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function applyTheme(mode, persist) {
    const safeMode = mode === "light" || mode === "dark" ? mode : "system";
    document.documentElement.setAttribute("data-theme", resolveTheme(safeMode));
    document.documentElement.setAttribute("data-theme-mode", safeMode);
    document.querySelectorAll("[data-set-theme]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-set-theme") === safeMode);
    });
    if (persist) {
      try { localStorage.setItem("set-theme-mode", safeMode); } catch (_) {}
      if (document.body.getAttribute("data-authenticated") === "true") {
        fetch("/api/theme", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": CSRF_TOKEN },
          body: JSON.stringify({ theme: safeMode }),
        }).catch(() => {});
      }
    }
  }

  const initialMode =
    document.body?.getAttribute("data-user-theme") ||
    (() => { try { return localStorage.getItem("set-theme-mode"); } catch (_) { return null; } })() ||
    "system";
  applyTheme(initialMode, false);

  document.querySelectorAll("[data-set-theme]").forEach((btn) => {
    btn.addEventListener("click", () => applyTheme(btn.getAttribute("data-set-theme"), true));
  });

  if (window.matchMedia) {
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
      if (document.documentElement.getAttribute("data-theme-mode") === "system") {
        applyTheme("system", false);
      }
    });
  }

  // -------------------------------------------------------------------------
  // Mobile Sidebar Drawer & Notification Dropdown
  // -------------------------------------------------------------------------
  const sidebar = document.getElementById("sidebar");
  const backdrop = document.getElementById("sidebarBackdrop");
  const menuBtn = document.getElementById("menuToggle");

  function setSidebarOpen(open) {
    if (!sidebar || !backdrop) return;
    sidebar.classList.toggle("open", open);
    backdrop.classList.toggle("open", open);
  }

  if (menuBtn) menuBtn.addEventListener("click", () => setSidebarOpen(!sidebar.classList.contains("open")));
  if (backdrop) backdrop.addEventListener("click", () => setSidebarOpen(false));

  const notifBtn = document.getElementById("notifBellBtn");
  const notifDropdown = document.getElementById("notifDropdown");
  if (notifBtn && notifDropdown) {
    notifBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = notifDropdown.classList.toggle("open");
      notifBtn.setAttribute("aria-expanded", String(open));
    });
    document.addEventListener("click", (e) => {
      if (!notifDropdown.contains(e.target) && e.target !== notifBtn) {
        notifDropdown.classList.remove("open");
        notifBtn.setAttribute("aria-expanded", "false");
      }
    });
  }

  // -------------------------------------------------------------------------
  // Toasts
  // -------------------------------------------------------------------------
  document.querySelectorAll(".toast").forEach((toast) => {
    const closeBtn = toast.querySelector(".toast-close");
    if (closeBtn) closeBtn.addEventListener("click", () => toast.remove());
    window.setTimeout(() => {
      if (toast.isConnected) {
        toast.style.opacity = "0";
        window.setTimeout(() => toast.remove(), 220);
      }
    }, 5200);
  });

  // -------------------------------------------------------------------------
  // Indian Rupee Formatter & Animated Counters / Progress Bars
  // -------------------------------------------------------------------------
  function formatInrPaise(paise) {
    const val = Number(paise || 0);
    const sign = val < 0 ? "-" : "";
    const abs = Math.round(Math.abs(val));
    const rupees = Math.floor(abs / 100);
    const rem = String(abs % 100).padStart(2, "0");
    const digits = String(rupees);
    let grouped = digits;
    if (digits.length > 3) {
      const last3 = digits.slice(-3);
      let rest = digits.slice(0, -3);
      const parts = [];
      while (rest.length > 2) {
        parts.unshift(rest.slice(-2));
        rest = rest.slice(0, -2);
      }
      if (rest) parts.unshift(rest);
      grouped = parts.join(",") + "," + last3;
    }
    return `${sign}\u20b9${grouped}.${rem}`;
  }

  document.querySelectorAll("[data-count-paise]").forEach((el) => {
    const target = Number(el.getAttribute("data-count-paise") || 0);
    if (reducedMotion || !Number.isFinite(target) || target === 0) {
      el.textContent = formatInrPaise(target);
      return;
    }
    const duration = 500;
    const start = performance.now();
    function tick(now) {
      const p = Math.min((now - start) / duration, 1);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = formatInrPaise(target * eased);
      if (p < 1) requestAnimationFrame(tick);
      else el.textContent = formatInrPaise(target);
    }
    requestAnimationFrame(tick);
  });

  document.querySelectorAll("[data-progress-width]").forEach((bar) => {
    const pct = Math.max(0, Math.min(100, Number(bar.getAttribute("data-progress-width") || 0)));
    if (reducedMotion) {
      bar.style.width = `${pct}%`;
    } else {
      requestAnimationFrame(() => {
        bar.style.width = `${pct}%`;
      });
    }
  });

  // -------------------------------------------------------------------------
  // Confirmation Modal for Delete Forms
  // -------------------------------------------------------------------------
  const confirmModal = document.getElementById("confirmModal");
  const confirmTitle = document.getElementById("confirmModalTitle");
  const confirmMessage = document.getElementById("confirmModalMessage");
  const confirmOk = document.getElementById("confirmModalOk");
  const confirmCancel = document.getElementById("confirmModalCancel");
  let pendingForm = null;

  function closeConfirm() {
    if (confirmModal) confirmModal.classList.remove("open");
    pendingForm = null;
  }

  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (e) => {
      if (!confirmModal) return;
      if (form.getAttribute("data-confirmed") === "1") return;
      e.preventDefault();
      pendingForm = form;
      if (confirmTitle) confirmTitle.textContent = form.getAttribute("data-confirm-title") || "Confirm Action";
      if (confirmMessage) confirmMessage.textContent = form.getAttribute("data-confirm") || "Are you sure?";
      confirmModal.classList.add("open");
      if (confirmOk) confirmOk.focus();
    });
  });

  if (confirmOk) {
    confirmOk.addEventListener("click", () => {
      if (pendingForm) {
        pendingForm.setAttribute("data-confirmed", "1");
        pendingForm.submit();
      }
      closeConfirm();
    });
  }
  if (confirmCancel) confirmCancel.addEventListener("click", closeConfirm);
  if (confirmModal) {
    confirmModal.addEventListener("click", (e) => {
      if (e.target === confirmModal) closeConfirm();
    });
  }

  // -------------------------------------------------------------------------
  // Transaction Detail Modal
  // -------------------------------------------------------------------------
  const detailModal = document.getElementById("detailModal");
  const detailBody = document.getElementById("detailModalBody");
  const detailEditLink = document.getElementById("detailModalEdit");
  const detailClose = document.getElementById("detailModalClose");

  function closeDetail() {
    if (detailModal) detailModal.classList.remove("open");
  }

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = String(text ?? "");
    return div.innerHTML;
  }

  document.querySelectorAll("[data-view-txn]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.getAttribute("data-view-txn");
      if (!detailModal || !detailBody || !id) return;
      detailBody.innerHTML = "<p class='text-muted'>Loading details...</p>";
      detailModal.classList.add("open");
      fetch(`/api/transactions/${encodeURIComponent(id)}`)
        .then((res) => (res.ok ? res.json() : Promise.reject(new Error("Could not load record"))))
        .then((d) => {
          const sign = d.kind === "income" ? "+" : "-";
          const amtCls = d.kind === "income" ? "text-income" : "text-expense";
          detailBody.innerHTML = `
            <dl class="detail-list">
              <dt>Title</dt><dd><strong>${escapeHtml(d.title)}</strong></dd>
              <dt>Type</dt><dd><span class="badge ${d.kind === "income" ? "badge-success" : "badge-danger"}">${escapeHtml(d.kind.toUpperCase())}</span></dd>
              <dt>Amount</dt><dd class="${amtCls} font-semibold">${sign}${escapeHtml(d.amount_formatted)}</dd>
              <dt>Category</dt><dd><span class="cat-pill"><span class="cat-dot" style="background:${escapeHtml(d.category_color)}"></span>${escapeHtml(d.category_name)}</span></dd>
              <dt>Date</dt><dd>${escapeHtml(d.date_formatted)}</dd>
              <dt>Payment Method</dt><dd>${escapeHtml(d.payment_method)}</dd>
              <dt>Notes</dt><dd>${d.description ? escapeHtml(d.description) : "<span class='text-muted'>None</span>"}</dd>
              <dt>Created</dt><dd>${escapeHtml(d.created_formatted)}</dd>
              <dt>Updated</dt><dd>${escapeHtml(d.updated_formatted)}</dd>
            </dl>
          `;
          if (detailEditLink) detailEditLink.href = `/transactions/${encodeURIComponent(d.id)}/edit`;
        })
        .catch(() => {
          detailBody.innerHTML = "<p class='text-expense'>Unable to load transaction details.</p>";
        });
    });
  });

  if (detailClose) detailClose.addEventListener("click", closeDetail);
  if (detailModal) {
    detailModal.addEventListener("click", (e) => {
      if (e.target === detailModal) closeDetail();
    });
  }

  // Savings Edit Modal
  const editGoalModal = document.getElementById("editGoalModal");
  document.querySelectorAll("[data-edit-goal]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (!editGoalModal) return;
      const form = document.getElementById("editGoalForm");
      form.action = `/savings/${encodeURIComponent(btn.getAttribute("data-goal-id"))}/edit`;
      document.getElementById("editGoalTitle").value = btn.getAttribute("data-goal-title") || "";
      document.getElementById("editGoalTarget").value = btn.getAttribute("data-goal-target") || "";
      document.getElementById("editGoalDate").value = btn.getAttribute("data-goal-date") || "";
      document.getElementById("editGoalNotes").value = btn.getAttribute("data-goal-notes") || "";
      editGoalModal.classList.add("open");
    });
  });
  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = document.getElementById(btn.getAttribute("data-close-modal"));
      if (target) target.classList.remove("open");
    });
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      setSidebarOpen(false);
      closeConfirm();
      closeDetail();
      if (editGoalModal) editGoalModal.classList.remove("open");
      if (notifDropdown) notifDropdown.classList.remove("open");
    }
  });

  // -------------------------------------------------------------------------
  // Transaction Form: Filter Category Options by Type (Expense / Income)
  // -------------------------------------------------------------------------
  const txnCategorySelect = document.getElementById("txnCategorySelect");
  const kindRadios = document.querySelectorAll('input[name="kind"][data-kind-switch]');
  if (txnCategorySelect && kindRadios.length > 0) {
    const allOptions = Array.from(txnCategorySelect.querySelectorAll("option[data-kind]"));
    function syncCategoryKind() {
      const selectedRadio = document.querySelector('input[name="kind"]:checked');
      const kind = selectedRadio ? selectedRadio.value : "expense";
      const submitLabel = document.getElementById("txnSubmitBtn");
      if (submitLabel && submitLabel.getAttribute("data-mode") === "add") {
        submitLabel.textContent = kind === "income" ? "Save Income" : "Save Expense";
      }
      let currentValid = false;
      allOptions.forEach((opt) => {
        const match = opt.getAttribute("data-kind") === kind;
        opt.hidden = !match;
        opt.disabled = !match;
        if (match && opt.selected) currentValid = true;
      });
      if (!currentValid) {
        const firstVisible = allOptions.find((opt) => opt.getAttribute("data-kind") === kind);
        if (firstVisible) firstVisible.selected = true;
      }
    }
    kindRadios.forEach((r) => r.addEventListener("change", syncCategoryKind));
    syncCategoryKind();
  }

  // -------------------------------------------------------------------------
  // Interactive Calendar Day Selector
  // -------------------------------------------------------------------------
  const calPanel = document.getElementById("calendarDayPanel");
  document.querySelectorAll("[data-cal-date]").forEach((cell) => {
    cell.addEventListener("click", () => {
      const iso = cell.getAttribute("data-cal-date");
      if (!calPanel || !iso) return;
      document.querySelectorAll(".cal-cell.selected").forEach((c) => c.classList.remove("selected"));
      cell.classList.add("selected");
      fetch(`/api/calendar/day?date=${encodeURIComponent(iso)}`)
        .then((res) => (res.ok ? res.json() : Promise.reject()))
        .then((data) => {
          document.getElementById("calPanelDate").textContent = data.date_label;
          document.getElementById("calPanelIncome").textContent = data.income_formatted;
          document.getElementById("calPanelExpense").textContent = data.expense_formatted;
          const addExp = document.getElementById("calQuickExpense");
          const addInc = document.getElementById("calQuickIncome");
          if (addExp) addExp.href = `/transactions/new?kind=expense&date=${encodeURIComponent(iso)}`;
          if (addInc) addInc.href = `/transactions/new?kind=income&date=${encodeURIComponent(iso)}`;

          const list = document.getElementById("calPanelList");
          if (!data.transactions.length) {
            list.innerHTML = `<div class="empty-state" style="padding:22px 10px;">
              <h3>No entries on this date</h3>
              <p>Use the quick-add buttons above to record an expense or income.</p>
            </div>`;
            return;
          }
          list.innerHTML = data.transactions
            .map((t) => {
              const cls = t.kind === "income" ? "amt-income" : "amt-expense";
              const sign = t.kind === "income" ? "+" : "-";
              return `<div class="flex-between" style="padding:10px 0; border-bottom:1px solid var(--border);">
                <div>
                  <div class="font-semibold">${escapeHtml(t.title)}</div>
                  <div class="text-muted" style="font-size:0.78rem;">
                    <span class="cat-dot" style="display:inline-block;vertical-align:middle;background:${escapeHtml(t.category_color)};margin-right:4px;"></span>
                    ${escapeHtml(t.category_name)} &middot; ${escapeHtml(t.payment_method)}
                  </div>
                </div>
                <div class="flex-gap">
                  <span class="${cls}">${sign}${escapeHtml(t.amount_formatted)}</span>
                  <a class="btn btn-ghost btn-sm" href="${escapeHtml(t.edit_url)}">Edit</a>
                </div>
              </div>`;
            })
            .join("");
        })
        .catch(() => {});
    });
  });

  // -------------------------------------------------------------------------
  // Local SVG Charts (Analytics Page)
  // -------------------------------------------------------------------------
  const analyticsDataEl = document.getElementById("analyticsData");
  if (analyticsDataEl) {
    let data = null;
    try { data = JSON.parse(analyticsDataEl.textContent || "{}"); } catch (_) {}

    const tooltip = document.createElement("div");
    tooltip.className = "chart-tooltip";
    document.body.appendChild(tooltip);

    function showTip(evt, text) {
      tooltip.textContent = text;
      tooltip.style.display = "block";
      tooltip.style.left = `${Math.min(window.innerWidth - 200, evt.clientX + 12)}px`;
      tooltip.style.top = `${Math.max(8, evt.clientY - 34)}px`;
    }
    function hideTip() {
      tooltip.style.display = "none";
    }

    const SVG_NS = "http://www.w3.org/2000/svg";
    function svgEl(tag, attrs = {}) {
      const el = document.createElementNS(SVG_NS, tag);
      Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, String(v)));
      return el;
    }

    // 1. Category Donut Chart
    const donutContainer = document.getElementById("categoryDonutChart");
    const legendContainer = document.getElementById("categoryDonutLegend");
    if (donutContainer && data && Array.isArray(data.categories)) {
      const cats = data.categories;
      const total = cats.reduce((acc, c) => acc + c.total_paise, 0);
      if (!cats.length || total <= 0) {
        donutContainer.innerHTML = "<div class='empty-state' style='padding:24px 8px;'><p>No expenses this month.</p></div>";
      } else {
        const size = 200;
        const cx = 100;
        const cy = 100;
        const r = 72;
        const circ = 2 * Math.PI * r;
        const svg = svgEl("svg", { viewBox: `0 0 ${size} ${size}`, role: "img", "aria-label": "Category spending donut chart" });

        svg.appendChild(svgEl("circle", { cx, cy, r, fill: "none", stroke: "var(--surface-hover)", "stroke-width": 26 }));
        let offset = 0;
        cats.forEach((cat) => {
          const frac = cat.total_paise / total;
          const dash = Math.max(frac * circ, 1.5);
          const seg = svgEl("circle", {
            cx,
            cy,
            r,
            fill: "none",
            stroke: cat.color || "#16856B",
            "stroke-width": 26,
            "stroke-dasharray": `${dash} ${circ - dash}`,
            "stroke-dashoffset": -offset,
            transform: `rotate(-90 ${cx} ${cy})`,
            style: "cursor:pointer; transition: opacity 0.15s ease;",
          });
          seg.addEventListener("mousemove", (evt) => {
            showTip(evt, `${cat.category_name}: ${formatInrPaise(cat.total_paise)} (${cat.percent}%)`);
          });
          seg.addEventListener("mouseleave", hideTip);
          svg.appendChild(seg);
          offset += dash;
        });

        const tLabel = svgEl("text", { x: cx, y: cy - 6, "text-anchor": "middle", fill: "var(--text-muted)", "font-size": 10, "font-weight": 600 });
        tLabel.textContent = "TOTAL SPENT";
        const tVal = svgEl("text", { x: cx, y: cy + 12, "text-anchor": "middle", fill: "var(--text)", "font-size": 14, "font-weight": 700 });
        tVal.textContent = formatInrPaise(total);
        svg.appendChild(tLabel);
        svg.appendChild(tVal);
        donutContainer.innerHTML = "";
        donutContainer.appendChild(svg);

        if (legendContainer) {
          legendContainer.innerHTML = cats
            .map(
              (c) => `<li>
                <span class="cat-pill"><span class="cat-dot" style="background:${escapeHtml(c.color)}"></span>${escapeHtml(c.category_name)}</span>
                <span class="font-semibold">${formatInrPaise(c.total_paise)} <span class="text-muted">(${c.percent}%)</span></span>
              </li>`
            )
            .join("");
        }
      }
    }

    // Helper for bar charts
    function renderBarChart(containerId, items, seriesDefs, ariaLabel) {
      const container = document.getElementById(containerId);
      if (!container || !Array.isArray(items) || !items.length) return;
      const w = 520;
      const h = 230;
      const padL = 56;
      const padR = 16;
      const padT = 18;
      const padB = 34;
      const plotW = w - padL - padR;
      const plotH = h - padT - padB;

      let maxVal = 0;
      items.forEach((it) => {
        seriesDefs.forEach((s) => {
          if (Number(it[s.key] || 0) > maxVal) maxVal = Number(it[s.key] || 0);
        });
      });
      if (maxVal <= 0) {
        container.innerHTML = "<div class='empty-state' style='padding:36px 8px;'><p>No data recorded for this period yet.</p></div>";
        return;
      }

      const svg = svgEl("svg", { viewBox: `0 0 ${w} ${h}`, role: "img", "aria-label": ariaLabel });
      // Grid lines
      for (let i = 0; i <= 4; i++) {
        const y = padT + (plotH * i) / 4;
        const val = maxVal * (1 - i / 4);
        svg.appendChild(svgEl("line", { x1: padL, y1: y, x2: w - padR, y2: y, stroke: "var(--border)", "stroke-dasharray": i === 4 ? "none" : "3 3" }));
        const lbl = svgEl("text", { x: padL - 8, y: y + 4, "text-anchor": "end", fill: "var(--text-muted)", "font-size": 10.5 });
        const rupees = Math.round(val / 100);
        lbl.textContent = rupees >= 1000 ? `\u20b9${(rupees / 1000).toFixed(rupees % 1000 === 0 ? 0 : 1)}k` : `\u20b9${rupees}`;
        svg.appendChild(lbl);
      }

      const groupW = plotW / items.length;
      const barGap = 4;
      const innerW = groupW * 0.68;
      const barW = Math.max(6, (innerW - barGap * (seriesDefs.length - 1)) / seriesDefs.length);

      items.forEach((item, idx) => {
        const gx = padL + idx * groupW + (groupW - (barW * seriesDefs.length + barGap * (seriesDefs.length - 1))) / 2;
        seriesDefs.forEach((s, si) => {
          const val = Number(item[s.key] || 0);
          const bh = Math.max(val > 0 ? 2 : 0, (val / maxVal) * plotH);
          const rect = svgEl("rect", {
            x: gx + si * (barW + barGap),
            y: padT + plotH - bh,
            width: barW,
            height: bh,
            rx: 3,
            fill: s.color,
            style: "cursor:pointer;",
          });
          rect.addEventListener("mousemove", (evt) => {
            showTip(evt, `${item.label} - ${s.label}: ${formatInrPaise(val)}`);
          });
          rect.addEventListener("mouseleave", hideTip);
          svg.appendChild(rect);
        });

        const xl = svgEl("text", { x: padL + idx * groupW + groupW / 2, y: h - 12, "text-anchor": "middle", fill: "var(--text-muted)", "font-size": 10 });
        xl.textContent = item.label;
        svg.appendChild(xl);
      });

      container.innerHTML = "";
      container.appendChild(svg);
    }

    if (data) {
      renderBarChart("monthlyExpenseChart", data.monthly_series, [{ key: "expense_paise", label: "Expenses", color: "#DC3545" }], "Monthly expense bar chart");
      renderBarChart(
        "incomeVsExpenseChart",
        data.monthly_series,
        [
          { key: "income_paise", label: "Income", color: "#16856B" },
          { key: "expense_paise", label: "Expenses", color: "#DC3545" },
        ],
        "Income versus expense comparison chart"
      );
      renderBarChart("last7DaysChart", data.last_7_days, [{ key: "expense_paise", label: "Spent", color: "#2E6F95" }], "Last seven days spending chart");
    }
  }
})();
