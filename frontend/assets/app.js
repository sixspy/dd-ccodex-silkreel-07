/* silkreel 前端：丝绸米白 + 胭脂粉步骤条 */
(function () {
  const TOKEN_KEY = "silkreel_token";
  const USER_KEY = "silkreel_user";

  function token() {
    return localStorage.getItem(TOKEN_KEY) || "";
  }

  function authHeaders() {
    const t = token();
    return t ? { Authorization: "Bearer " + t } : {};
  }

  function saveSession(data) {
    localStorage.setItem(TOKEN_KEY, data.token);
    localStorage.setItem(USER_KEY, JSON.stringify(data.user || {}));
  }

  function clearSession() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
    window.location.href = "/login.html";
  }

  function requireAuth() {
    if (!token()) {
      window.location.href = "/login.html";
      return false;
    }
    return true;
  }

  async function api(path, options) {
    const opts = Object.assign({ headers: {} }, options || {});
    opts.headers = Object.assign({}, authHeaders(), opts.headers || {});
    if (opts.body && typeof opts.body === "object" && !(opts.body instanceof FormData)) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.body);
    }
    const res = await fetch(path, opts);
    const text = await res.text();
    let data;
    try {
      data = text ? JSON.parse(text) : null;
    } catch (e) {
      data = { detail: text || res.statusText };
    }
    if (!res.ok) {
      const msg = (data && data.detail) || res.statusText;
      throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
    }
    return data;
  }

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach((k) => {
        if (k === "className") node.className = attrs[k];
        else if (k === "text") node.textContent = attrs[k];
        else if (k.startsWith("on") && typeof attrs[k] === "function") {
          node.addEventListener(k.slice(2).toLowerCase(), attrs[k]);
        } else node.setAttribute(k, attrs[k]);
      });
    }
    (children || []).forEach((c) => {
      if (typeof c === "string") node.appendChild(document.createTextNode(c));
      else if (c) node.appendChild(c);
    });
    return node;
  }

  function flash(container, message, kind) {
    if (!container) return;
    container.innerHTML = "";
    container.appendChild(el("div", { className: "flash " + (kind || "err"), text: message }));
  }

  function renderTable(columns, rows) {
    const table = el("table", { className: "data" });
    const thead = el("thead");
    const hr = el("tr");
    columns.forEach((c) => hr.appendChild(el("th", { text: c.label })));
    thead.appendChild(hr);
    table.appendChild(thead);
    const tbody = el("tbody");
    rows.forEach((row) => {
      const tr = el("tr");
      columns.forEach((c) => {
        const val = typeof c.render === "function" ? c.render(row) : row[c.key];
        tr.appendChild(el("td", { text: val == null ? "" : String(val) }));
      });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    return table;
  }

  function paintUserBar() {
    const bar = document.getElementById("userbar");
    if (!bar) return;
    let user = {};
    try {
      user = JSON.parse(localStorage.getItem(USER_KEY) || "{}");
    } catch (e) {
      user = {};
    }
    bar.textContent = user.display ? user.display + "（" + user.role_code + "）" : "";
    const logout = document.getElementById("logout-btn");
    if (logout) logout.addEventListener("click", clearSession);
  }

  function paintStepbar(steps, counts) {
    const host = document.getElementById("stepbar");
    if (!host || !steps) return;
    host.innerHTML = "";
    steps.forEach((s, i) => {
      const cnt = counts && counts[i] != null ? counts[i] : 0;
      const done = cnt > 0;
      host.appendChild(
        el("div", { className: "step" + (done ? " done" : "") }, [
          el("strong", { text: s.label }),
          el("span", { text: s.hint + " · " + cnt }),
        ])
      );
    });
  }

  async function loadMetaStepbar() {
    try {
      const meta = await api("/api/meta");
      const dash = await api("/api/dashboard");
      const counts = (dash.pipeline || []).map((p) => p.count);
      paintStepbar(meta.process_steps, counts);
    } catch (e) {
      /* 首页可忽略 */
    }
  }

  async function loginPage() {
    const form = document.getElementById("login-form");
    const err = document.getElementById("login-err");
    if (!form) return;
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(form);
      try {
        const data = await api("/api/login", {
          method: "POST",
          body: {
            login_name: fd.get("login_name"),
            password: fd.get("password"),
          },
        });
        saveSession(data);
        window.location.href = "/index.html";
      } catch (e) {
        flash(err, e.message, "err");
      }
    });
  }

  async function dashboardPage() {
    if (!requireAuth()) return;
    paintUserBar();
    const err = document.getElementById("dash-err");
    const kpi = document.getElementById("kpi-grid");
    const pipe = document.getElementById("pipeline-list");
    try {
      const data = await api("/api/dashboard");
      const meta = await api("/api/meta");
      let link = {};
      try {
        link = await api("/api/link-board");
      } catch (e) {
        link = {};
      }
      paintStepbar(
        meta.process_steps,
        (data.pipeline || []).map((p) => p.count)
      );
      if (kpi) {
        kpi.innerHTML = "";
        const items = [
          ["锁定茧批", data.cocoon.locked],
          ["在煮场次", data.cook.open],
          ["封存曲线", data.denier.sealed],
          ["落丝筒管", data.bobbin.count],
          ["正式合格检", data.cohesion.formal_ok],
          ["在库丝绞", data.skein.in_stock],
          ["正式换筒", link.formal_changes ?? 0],
          ["影子换筒匣", link.shadow_changes ?? 0],
        ];
        items.forEach(([label, num]) => {
          kpi.appendChild(
            el("div", { className: "kpi" }, [
              el("div", { className: "num", text: String(num) }),
              el("div", { className: "muted", text: label }),
            ])
          );
        });
      }
      if (pipe) {
        pipe.innerHTML = "";
        (data.pipeline || []).forEach((p) => {
          pipe.appendChild(
            el("div", { className: "card" }, [
              el("h3", { text: p.label + " · " + p.count }),
              el("p", { className: "muted", text: p.hint }),
            ])
          );
        });
      }
    } catch (e) {
      flash(err, e.message, "err");
    }
  }

  async function cocoonPage() {
    if (!requireAuth()) return;
    paintUserBar();
    loadMetaStepbar();
    const list = document.getElementById("batch-list");
    const err = document.getElementById("page-err");
    const form = document.getElementById("batch-form");
    async function reload() {
      try {
        const rows = await api("/api/batches");
        if (list) {
          list.innerHTML = "";
          list.appendChild(
            renderTable(
              [
                { key: "batch_code", label: "批号" },
                { key: "sort_grade", label: "分级" },
                { key: "net_kg", label: "净重kg" },
                {
                  key: "locked",
                  label: "锁定",
                  render: (r) => (r.locked ? "已锁" : "未锁"),
                },
              ],
              rows
            )
          );
        }
      } catch (e) {
        flash(err, e.message, "err");
      }
    }
    if (form) {
      form.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const fd = new FormData(form);
        try {
          await api("/api/batches", {
            method: "POST",
            body: {
              batch_code: fd.get("batch_code"),
              origin_hall: fd.get("origin_hall"),
              gross_kg: parseFloat(fd.get("gross_kg")),
              net_kg: parseFloat(fd.get("net_kg")),
              note: fd.get("note") || "",
            },
          });
          form.reset();
          reload();
        } catch (e) {
          flash(err, e.message, "err");
        }
      });
    }
    const lockForm = document.getElementById("lock-form");
    if (lockForm) {
      lockForm.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const id = parseInt(new FormData(lockForm).get("batch_id"), 10);
        try {
          await api("/api/batches/" + id + "/lock", { method: "POST" });
          reload();
        } catch (e) {
          flash(err, e.message, "err");
        }
      });
    }
    reload();
  }

  async function cookPage() {
    if (!requireAuth()) return;
    paintUserBar();
    loadMetaStepbar();
    const err = document.getElementById("page-err");
    const list = document.getElementById("cook-list");
    const form = document.getElementById("cook-form");
    async function reload() {
      try {
        const rows = await api("/api/cook-sessions");
        if (list) {
          list.innerHTML = "";
          list.appendChild(
            renderTable(
              [
                { key: "session_code", label: "场次" },
                { key: "batch_code", label: "茧批" },
                { key: "bath_lane", label: "槽列" },
                {
                  key: "closed",
                  label: "状态",
                  render: (r) => (r.closed ? "已收锅" : "煮茧中"),
                },
              ],
              rows
            )
          );
        }
      } catch (e) {
        flash(err, e.message, "err");
      }
    }
    if (form) {
      form.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const fd = new FormData(form);
        try {
          await api("/api/cook-sessions", {
            method: "POST",
            body: {
              session_code: fd.get("session_code"),
              batch_id: parseInt(fd.get("batch_id"), 10),
              bath_lane: fd.get("bath_lane"),
              target_cycles: parseInt(fd.get("target_cycles") || "3", 10),
              note: fd.get("note") || "",
            },
          });
          reload();
        } catch (e) {
          flash(err, e.message, "err");
        }
      });
    }
    reload();
  }

  async function denierPage() {
    if (!requireAuth()) return;
    paintUserBar();
    loadMetaStepbar();
    const err = document.getElementById("page-err");
    const list = document.getElementById("curve-list");
    async function reload() {
      try {
        const rows = await api("/api/curves");
        if (list) {
          list.innerHTML = "";
          list.appendChild(
            renderTable(
              [
                { key: "curve_code", label: "曲线号" },
                { key: "avg_denier", label: "均纤" },
                { key: "cv_pct", label: "不匀%" },
                {
                  key: "sealed",
                  label: "封存",
                  render: (r) => (r.sealed ? "已封存" : "草稿"),
                },
              ],
              rows
            )
          );
        }
      } catch (e) {
        flash(err, e.message, "err");
      }
    }
    const form = document.getElementById("curve-form");
    if (form) {
      form.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const fd = new FormData(form);
        try {
          await api("/api/curves", {
            method: "POST",
            body: {
              curve_code: fd.get("curve_code"),
              session_id: parseInt(fd.get("session_id"), 10),
              spindle_lane: fd.get("spindle_lane"),
              as_shadow: fd.get("as_shadow") === "1",
            },
          });
          reload();
        } catch (e) {
          flash(err, e.message, "err");
        }
      });
    }
    reload();
  }

  async function skeinPage() {
    if (!requireAuth()) return;
    paintUserBar();
    loadMetaStepbar();
    const err = document.getElementById("page-err");
    const lots = document.getElementById("lot-list");
    const ships = document.getElementById("ship-list");
    async function reload() {
      try {
        const lotRows = await api("/api/skein-lots");
        const shipRows = await api("/api/ship-manifests");
        if (lots) {
          lots.innerHTML = "";
          lots.appendChild(
            renderTable(
              [
                { key: "lot_code", label: "丝绞号" },
                { key: "warehouse_slot", label: "库位" },
                { key: "remaining_m", label: "余长m" },
                { key: "status", label: "状态" },
              ],
              lotRows
            )
          );
        }
        if (ships) {
          ships.innerHTML = "";
          ships.appendChild(
            renderTable(
              [
                { key: "manifest_code", label: "运单" },
                { key: "ship_kg", label: "出库kg" },
                { key: "deducted_m", label: "扣余m" },
                { key: "remaining_m_after", label: "剩余m" },
              ],
              shipRows
            )
          );
        }
      } catch (e) {
        flash(err, e.message, "err");
      }
    }
    reload();
  }

  async function stubsPage() {
    if (!requireAuth()) return;
    paintUserBar();
    const err = document.getElementById("page-err");
    const denierBox = document.getElementById("denier-stub");
    const bathBox = document.getElementById("bath-stub");
    async function reload() {
      try {
        const d = await api("/api/stubs/denier");
        const b = await api("/api/stubs/bath");
        if (denierBox) {
          denierBox.textContent =
            "纤度仪：" + (d.linked ? "已联机" : "空桩") + "，末读 " + (d.last_denier ?? "—");
        }
        if (bathBox) {
          bathBox.textContent =
            "槽温探针：" + (b.linked ? "已联机" : "空桩") + "，末读 " + (b.last_temp_c ?? "—") + "℃";
        }
      } catch (e) {
        flash(err, e.message, "err");
      }
    }
    const dForm = document.getElementById("denier-stub-form");
    if (dForm) {
      dForm.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const fd = new FormData(dForm);
        try {
          await api("/api/stubs/denier", {
            method: "PATCH",
            body: {
              linked: fd.get("linked") === "1",
              last_denier: parseFloat(fd.get("last_denier")),
            },
          });
          reload();
        } catch (e) {
          flash(err, e.message, "err");
        }
      });
    }
    const bForm = document.getElementById("bath-stub-form");
    if (bForm) {
      bForm.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const fd = new FormData(bForm);
        try {
          await api("/api/stubs/bath", {
            method: "PATCH",
            body: {
              linked: fd.get("linked") === "1",
              last_temp_c: parseFloat(fd.get("last_temp_c")),
            },
          });
          reload();
        } catch (e) {
          flash(err, e.message, "err");
        }
      });
    }
    reload();
  }

  async function tensionPage() {
    if (!requireAuth()) return;
    paintUserBar();
    loadMetaStepbar();
    const err = document.getElementById("page-err");
    const gateBox = document.getElementById("gate-box");
    const ledgerBox = document.getElementById("tension-ledger");
    const formalBox = document.getElementById("formal-changes");
    const cageBox = document.getElementById("shadow-changes");
    const machineInput = document.getElementById("machine-code");
    const form = document.getElementById("change-form");

    function paintGate(g) {
      if (!gateBox) return;
      gateBox.innerHTML = "";
      const ok = g.changeable;
      gateBox.appendChild(
        el("div", { className: "flash " + (ok ? "ok" : "err") }, [
          el("strong", { text: "张力闸：" + g.gate_status }),
          el(
            "span",
            {
              text:
                " · 本机末读 " +
                (g.latest_tension_cn == null ? "—" : g.latest_tension_cn) +
                " cN（达标带 " +
                g.band_cn[0] +
                "–" +
                g.band_cn[1] +
                " cN）",
            }
          ),
        ])
      );
    }

    async function reload() {
      const machine = (machineInput && machineInput.value) || "张力机-庚01";
      try {
        const gate = await api(
          "/api/tension-page?machine_code=" + encodeURIComponent(machine)
        );
        paintGate(gate);
        const led = await api(
          "/api/tension-ledger?machine_code=" + encodeURIComponent(machine)
        );
        if (ledgerBox) {
          ledgerBox.innerHTML = "";
          ledgerBox.appendChild(
            renderTable(
              [
                { key: "curve_code", label: "曲线" },
                { key: "seq", label: "序" },
                { key: "denier", label: "纤度" },
                { key: "tension_cn", label: "张力cN" },
                { key: "source", label: "来源" },
              ],
              led.rows
            )
          );
        }
        const formal = await api("/api/bobbin-changes");
        if (formalBox) {
          formalBox.innerHTML = "";
          formalBox.appendChild(
            renderTable(
              [
                { key: "change_code", label: "换筒号" },
                { key: "machine_code", label: "机台" },
                { key: "tension_cn", label: "回执cN" },
                { key: "bobbin_no", label: "筒号" },
              ],
              formal.formal
            )
          );
        }
        const cage = await api("/api/shadow-bobbin-changes");
        if (cageBox) {
          cageBox.innerHTML = "";
          cageBox.appendChild(
            renderTable(
              [
                { key: "change_code", label: "换筒号" },
                { key: "machine_code", label: "机台" },
                { key: "tension_cn", label: "回执cN" },
                { key: "reason", label: "入匣原因" },
                { key: "promoted", label: "升正", render: (r) => (r.promoted ? "已升" : "冻结") },
              ],
              cage.rows
            )
          );
        }
      } catch (e) {
        flash(err, e.message, "err");
      }
    }

    if (machineInput) machineInput.addEventListener("change", reload);
    if (form) {
      form.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const fd = new FormData(form);
        try {
          await api("/api/bobbin-changes", {
            method: "POST",
            body: {
              change_code: fd.get("change_code"),
              session_id: parseInt(fd.get("session_id"), 10),
              curve_id: parseInt(fd.get("curve_id"), 10),
              bobbin_no: fd.get("bobbin_no"),
              machine_code: fd.get("machine_code"),
            },
          });
          form.reset();
          reload();
        } catch (e) {
          flash(err, e.message, "err");
          reload();
        }
      });
    }
    reload();
  }

  async function bobbinPage() {
    if (!requireAuth()) return;
    paintUserBar();
    loadMetaStepbar();
    const err = document.getElementById("page-err");
    const list = document.getElementById("spool-list");
    const form = document.getElementById("spool-form");
    async function reload() {
      try {
        const rows = await api("/api/spools");
        if (list) {
          list.innerHTML = "";
          list.appendChild(
            renderTable(
              [
                { key: "spool_code", label: "筒号" },
                { key: "session_code", label: "场次" },
                { key: "net_g", label: "净重g" },
                { key: "length_m", label: "计长m" },
                { key: "status", label: "状态" },
              ],
              rows
            )
          );
        }
      } catch (e) {
        flash(err, e.message, "err");
      }
    }
    if (form) {
      form.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const fd = new FormData(form);
        try {
          await api("/api/spools", {
            method: "POST",
            body: {
              spool_code: fd.get("spool_code"),
              session_id: parseInt(fd.get("session_id"), 10),
              curve_id: fd.get("curve_id") ? parseInt(fd.get("curve_id"), 10) : null,
              gross_g: parseFloat(fd.get("gross_g")),
              tare_g: parseFloat(fd.get("tare_g")),
              length_m: parseFloat(fd.get("length_m")),
            },
          });
          form.reset();
          reload();
        } catch (e) {
          flash(err, e.message, "err");
        }
      });
    }
    reload();
  }

  function markNav() {
    const path = window.location.pathname.split("/").pop() || "";
    document.querySelectorAll(".hnav a").forEach((a) => {
      const href = a.getAttribute("href") || "";
      if (href.endsWith(path)) a.classList.add("active");
    });
  }

  const page = document.body && document.body.dataset.page;
  markNav();
  if (page === "login") loginPage();
  else if (page === "dashboard") dashboardPage();
  else if (page === "cocoon") cocoonPage();
  else if (page === "cook") cookPage();
  else if (page === "denier") denierPage();
  else if (page === "tension") tensionPage();
  else if (page === "bobbin") bobbinPage();
  else if (page === "skein") skeinPage();
  else if (page === "stubs") stubsPage();
})();