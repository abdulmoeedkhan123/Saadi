(() => {
  const $ = (id) => document.getElementById(id);
  let language = "en";
  let cashAccounts = [];

  const translations = {
    "No records found.": "کوئی ریکارڈ نہیں ملا۔",
    "Upload complete.": "اپ لوڈ مکمل ہوگیا۔",
    "OCR processing complete.": "او سی آر پروسیسنگ مکمل ہوگئی۔",
    "Row review saved.": "قطار کا جائزہ محفوظ ہوگیا۔",
    "Row posted to ledger.": "قطار لیجر میں پوسٹ ہوگئی۔",
    "Stock entry saved.": "اسٹاک اندراج محفوظ ہوگیا۔",
    "Staff entry saved.": "اسٹاف اندراج محفوظ ہوگیا۔",
    "Please choose a cash account first.": "پہلے کیش اکاؤنٹ منتخب کریں۔",
    "OCR processing failed": "او سی آر پروسیسنگ ناکام",
  };

  const t = (text) => (language === "ur" ? (translations[text] || text) : text);

  function notice(message) {
    const root = $("notice");
    root.textContent = t(message);
    root.classList.add("show");
  }

  function csrfToken() {
    return (
      document.cookie
        .split("; ")
        .find((item) => item.startsWith("csrftoken="))
        ?.split("=")[1] || ""
    );
  }

  async function api(url, options = {}) {
    const headers = { ...(options.headers || {}) };
    const request = { credentials: "same-origin", ...options, headers };
    if (options.body && !(options.body instanceof FormData)) {
      request.headers["Content-Type"] = "application/json";
    }
    if ((options.method || "GET") !== "GET") {
      request.headers["X-CSRFToken"] = csrfToken();
    }
    const response = await fetch(url, request);
    let payload = {};
    try {
      payload = await response.json();
    } catch {
      payload = {};
    }
    if (!response.ok) {
      const errorText = payload.detail || JSON.stringify(payload.errors || payload);
      throw new Error(errorText || response.statusText);
    }
    return payload;
  }

  function formatMoney(value) {
    return new Intl.NumberFormat(language === "ur" ? "ur-PK" : "en-PK", {
      style: "currency",
      currency: "PKR",
      maximumFractionDigits: 2,
    }).format(Number(value || 0));
  }

  function renderTable(target, columns, rows) {
    const root = $(target);
    if (!rows.length) {
      root.innerHTML = `<div class="empty">${t("No records found.")}</div>`;
      return;
    }
    root.innerHTML =
      `<table><thead><tr>${columns
        .map((column) => `<th>${column.label}</th>`)
        .join("")}</tr></thead><tbody>` +
      rows
        .map(
          (row) =>
            `<tr>${columns
              .map((column) => `<td>${column.render(row) ?? "—"}</td>`)
              .join("")}</tr>`,
        )
        .join("") +
      "</tbody></table>";
  }

  async function loadCashAccounts() {
    const payload = await api("/api/v1/cashbook/accounts/");
    cashAccounts = payload.results || [];
    const accountOptions = cashAccounts
      .map(
        (account) =>
          `<option value="${account.id}">${account.name} · ${formatMoney(account.balance)}</option>`,
      )
      .join("");
    $("post-account").innerHTML =
      accountOptions || `<option value="">${t("Please choose a cash account first.")}</option>`;
  }

  async function loadSuppliersAndItems() {
    const [suppliers, items] = await Promise.all([
      api("/api/v1/suppliers/"),
      api("/api/v1/inventory/items/"),
    ]);
    $("stock-supplier").innerHTML = (suppliers.results || [])
      .map((supplier) => `<option value="${supplier.id}">${supplier.name_en}</option>`)
      .join("");
    $("stock-item").innerHTML = (items.results || [])
      .map((item) => `<option value="${item.id}">${item.sku} · ${item.name_en}</option>`)
      .join("");
  }

  async function loadEmployees() {
    const payload = await api("/api/v1/workforce/employees/");
    $("staff-employee").innerHTML = (payload.results || [])
      .map((employee) => `<option value="${employee.id}">${employee.employee_code} · ${employee.name_en}</option>`)
      .join("");
  }

  async function loadRoznamchaPosted() {
    const payload = await api("/api/v1/cashbook/entries/?page=1&page_size=100");
    const rows = (payload.results || []).filter(
      (entry) =>
        String(entry.reference || "").startsWith("ROZ-") ||
        String(entry.category || "").includes("roznamcha"),
    );
    renderTable(
      "roznamcha-posted",
      [
        { label: "Date", render: (row) => row.transaction_date },
        { label: "Type", render: (row) => row.entry_type },
        { label: "Description", render: (row) => `${row.description || ""} ${row.description_ur || ""}`.trim() },
        { label: "Amount", render: (row) => formatMoney(row.amount) },
        { label: "Reference", render: (row) => row.reference || "" },
      ],
      rows,
    );
  }

  async function loadScans() {
    const payload = await api("/api/v1/roznamcha/scans/");
    const scans = payload.results || [];
    $("scan-list").innerHTML =
      scans
        .map(
          (scan) =>
            `<div class="scan">
              <div>
                <strong>${scan.original_filename}</strong>
                <small>${scan.status} · ${scan.page_type} · ${scan.register_date || "no date"}</small>
              </div>
              <div>
                <button class="row-action" type="button" data-process-scan="${scan.id}">Process</button>
                <button class="row-action" type="button" data-open-scan="${scan.id}">Open</button>
              </div>
            </div>`,
        )
        .join("") || `<div class="empty">${t("No records found.")}</div>`;

    document.querySelectorAll("[data-process-scan]").forEach((button) => {
      button.onclick = () => processScan(button.dataset.processScan);
    });
    document.querySelectorAll("[data-open-scan]").forEach((button) => {
      button.onclick = () => openScan(button.dataset.openScan);
    });
  }

  async function processScan(scanId) {
    try {
      await api(`/api/v1/roznamcha/scans/${scanId}/process/`, { method: "POST" });
      notice("OCR processing complete.");
      await loadScans();
      await openScan(scanId);
    } catch (error) {
      notice(`${t("OCR processing failed")}: ${error.message}`);
    }
  }

  async function openScan(scanId) {
    const payload = await api(`/api/v1/roznamcha/scans/${scanId}/draft-rows/`);
    const rows = payload.results || [];
    renderTable(
      "scan-review",
      [
        { label: "Row", render: (row) => row.row_number },
        { label: "Date", render: (row) => row.transaction_date || "" },
        { label: "Type", render: (row) => `${row.entry_type_label_en} / ${row.entry_type_label_ur}` },
        { label: "Description", render: (row) => `${row.description_ur || ""} ${row.description_en || ""}`.trim() },
        { label: "Amount", render: (row) => (row.amount ? formatMoney(row.amount) : "") },
        { label: "Status", render: (row) => `${row.status_label_en} / ${row.status_label_ur}` },
        {
          label: "Actions",
          render: (row) =>
            row.posted_at
              ? "Posted"
              : `<button class="row-action" type="button" data-row-review="${row.id}" data-next-status="accepted">Accept</button>
                 <button class="row-action" type="button" data-row-review="${row.id}" data-next-status="rejected">Reject</button>
                 <button class="row-action" type="button" data-row-post="${row.id}" data-entry-type="${row.entry_type}" data-amount="${row.amount || ""}">Post</button>`,
        },
      ],
      rows,
    );
    bindScanRowActions(scanId);
  }

  function bindScanRowActions(scanId) {
    document.querySelectorAll("[data-row-review]").forEach((button) => {
      button.onclick = async () => {
        await api(`/api/v1/roznamcha/draft-rows/${button.dataset.rowReview}/review/`, {
          method: "PATCH",
          body: JSON.stringify({ status: button.dataset.nextStatus }),
        });
        notice("Row review saved.");
        await openScan(scanId);
      };
    });
    document.querySelectorAll("[data-row-post]").forEach((button) => {
      button.onclick = async () => {
        const accountId = $("post-account").value;
        if (!accountId) {
          notice("Please choose a cash account first.");
          return;
        }
        const payload = { account_id: Number(accountId) };
        if (button.dataset.entryType === "expense") {
          payload.paid_amount = button.dataset.amount || "0";
        }
        await api(`/api/v1/roznamcha/draft-rows/${button.dataset.rowPost}/post/`, {
          method: "POST",
          body: JSON.stringify(payload),
        });
        notice("Row posted to ledger.");
        await openScan(scanId);
        await loadRoznamchaPosted();
      };
    });
  }

  async function saveScan(event) {
    event.preventDefault();
    const formData = new FormData(event.currentTarget);
    const created = await api("/api/v1/roznamcha/scans/", {
      method: "POST",
      body: formData,
    });
    notice("Upload complete.");
    await loadScans();
    await openScan(created.id);
  }

  async function saveStockEntry(event) {
    event.preventDefault();
    const formData = new FormData(event.currentTarget);
    const payload = {
      supplier_id: Number(formData.get("supplier_id")),
      purchase_date: formData.get("purchase_date"),
      invoice_number: formData.get("invoice_number") || "",
      notes: formData.get("notes") || "",
      lines: [
        {
          item_id: Number(formData.get("item_id")),
          quantity: formData.get("quantity"),
          unit_cost: formData.get("unit_cost"),
        },
      ],
    };
    await api("/api/v1/purchases/", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    notice("Stock entry saved.");
    event.currentTarget.reset();
    $("stock-date").value = new Date().toISOString().slice(0, 10);
    await loadStockLists();
  }

  async function loadStockLists() {
    const [itemsPayload, movementPayload] = await Promise.all([
      api("/api/v1/inventory/items/"),
      api("/api/v1/inventory/stock-movements/"),
    ]);
    renderTable(
      "stock-list",
      [
        { label: "SKU", render: (row) => row.sku },
        { label: "Item", render: (row) => `${row.name_en} ${row.name_ur || ""}`.trim() },
        { label: "Unit", render: (row) => row.unit },
        { label: "Current stock", render: (row) => row.current_stock },
        { label: "Reorder level", render: (row) => row.reorder_level },
      ],
      itemsPayload.results || [],
    );
    renderTable(
      "stock-movements",
      [
        { label: "ID", render: (row) => row.id },
        { label: "Item ID", render: (row) => row.item_id },
        { label: "Type", render: (row) => row.movement_type },
        { label: "Quantity", render: (row) => row.quantity },
        { label: "Notes", render: (row) => row.notes || "" },
        { label: "Time", render: (row) => row.created_at },
      ],
      (movementPayload.results || []).slice(0, 100),
    );
  }

  async function saveStaffEntry(event) {
    event.preventDefault();
    const formData = new FormData(event.currentTarget);
    const payload = {
      employee_id: Number(formData.get("employee_id")),
      transaction_date: formData.get("transaction_date"),
      balance_side: formData.get("balance_side"),
      effect: formData.get("effect"),
      entry_type: formData.get("entry_type"),
      amount: formData.get("amount"),
      description_ur: formData.get("description_ur") || "",
      description_en: formData.get("description_en") || "",
      reference: formData.get("reference") || "",
    };
    await api("/api/v1/workforce/employee-ledger/", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    notice("Staff entry saved.");
    event.currentTarget.reset();
    $("staff-date").value = new Date().toISOString().slice(0, 10);
    await loadStaffLedger();
  }

  async function loadStaffLedger() {
    const payload = await api("/api/v1/workforce/employee-ledger/");
    renderTable(
      "staff-ledger-list",
      [
        { label: "Date", render: (row) => row.transaction_date },
        { label: "Employee", render: (row) => row.employee_code },
        { label: "Type", render: (row) => row.entry_type },
        { label: "Balance side", render: (row) => row.balance_side },
        { label: "Effect", render: (row) => row.effect },
        { label: "Amount", render: (row) => formatMoney(row.amount) },
        { label: "Urdu description", render: (row) => row.description_ur || "" },
        { label: "Reference", render: (row) => row.reference || "" },
      ],
      payload.results || [],
    );
  }

  function setLanguage(next) {
    language = next;
    document.documentElement.lang = next;
    document.documentElement.dir = next === "ur" ? "rtl" : "ltr";
    document.querySelectorAll("[data-en][data-ur]").forEach((node) => {
      node.textContent = node.dataset[next];
    });
    $("lang-en").classList.toggle("active", next === "en");
    $("lang-ur").classList.toggle("active", next === "ur");
  }

  function bindTabs() {
    document.querySelectorAll(".tab").forEach((button) => {
      button.onclick = async () => {
        document.querySelectorAll(".tab,.panel").forEach((node) => node.classList.remove("active"));
        button.classList.add("active");
        $(button.dataset.panel).classList.add("active");
        if (button.dataset.panel === "roznamcha") {
          await Promise.all([loadScans(), loadRoznamchaPosted()]);
        } else if (button.dataset.panel === "stock") {
          await loadStockLists();
        } else if (button.dataset.panel === "staff") {
          await loadStaffLedger();
        }
      };
    });
  }

  async function init() {
    $("scan-upload").onsubmit = saveScan;
    $("stock-purchase-form").onsubmit = saveStockEntry;
    $("staff-ledger-form").onsubmit = saveStaffEntry;
    $("lang-en").onclick = () => setLanguage("en");
    $("lang-ur").onclick = () => setLanguage("ur");
    $("refresh-scans").onclick = () => loadScans();
    $("stock-date").value = new Date().toISOString().slice(0, 10);
    $("staff-date").value = new Date().toISOString().slice(0, 10);
    bindTabs();
    await Promise.all([loadCashAccounts(), loadSuppliersAndItems(), loadEmployees()]);
    await Promise.all([loadScans(), loadRoznamchaPosted()]);
  }

  init().catch((error) => notice(error.message));
})();
