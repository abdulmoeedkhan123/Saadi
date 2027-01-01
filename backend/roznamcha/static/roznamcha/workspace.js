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

  function el(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (key === "className") {
        node.className = value;
      } else if (key === "dataset") {
        for (const [dataKey, dataValue] of Object.entries(value)) {
          node.dataset[dataKey] = String(dataValue ?? "");
        }
      } else {
        node.setAttribute(key, String(value ?? ""));
      }
    }
    for (const child of children) {
      if (child === null || child === undefined) continue;
      node.appendChild(
        child instanceof Node ? child : document.createTextNode(String(child)),
      );
    }
    return node;
  }

  function renderTable(target, columns, rows) {
    const root = $(target);
    root.replaceChildren();
    if (!rows.length) {
      root.appendChild(el("div", { className: "empty" }, [t("No records found.")]));
      return;
    }
    const headerRow = el(
      "tr",
      {},
      columns.map((column) => el("th", {}, [column.label])),
    );
    const bodyRows = rows.map((row) =>
      el(
        "tr",
        {},
        columns.map((column) => {
          const content = column.render(row);
          return el("td", {}, Array.isArray(content) ? content : [content ?? "—"]);
        }),
      ),
    );
    root.appendChild(
      el("table", {}, [
        el("thead", {}, [headerRow]),
        el("tbody", {}, bodyRows),
      ]),
    );
  }

  function populateSelect(id, items, getValue, getLabel, emptyLabel) {
    const select = $(id);
    select.replaceChildren();
    if (!items.length) {
      if (emptyLabel) {
        select.appendChild(el("option", { value: "" }, [emptyLabel]));
      }
      return;
    }
    for (const item of items) {
      select.appendChild(el("option", { value: getValue(item) }, [getLabel(item)]));
    }
  }

  async function loadCashAccounts() {
    const payload = await api("/api/v1/cashbook/accounts/");
    cashAccounts = payload.results || [];
    populateSelect(
      "post-account",
      cashAccounts,
      (account) => account.id,
      (account) => `${account.name} · ${formatMoney(account.balance)}`,
      t("Please choose a cash account first."),
    );
  }

  async function loadSuppliersAndItems() {
    const [suppliers, items] = await Promise.all([
      api("/api/v1/suppliers/"),
      api("/api/v1/inventory/items/"),
    ]);
    populateSelect(
      "stock-supplier",
      suppliers.results || [],
      (supplier) => supplier.id,
      (supplier) => supplier.name_en,
    );
    populateSelect(
      "stock-item",
      items.results || [],
      (item) => item.id,
      (item) => `${item.sku} · ${item.name_en}`,
    );
  }

  async function loadEmployees() {
    const payload = await api("/api/v1/workforce/employees/");
    populateSelect(
      "staff-employee",
      payload.results || [],
      (employee) => employee.id,
      (employee) => `${employee.employee_code} · ${employee.name_en}`,
    );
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
    const root = $("scan-list");
    root.replaceChildren();
    if (!scans.length) {
      root.appendChild(el("div", { className: "empty" }, [t("No records found.")]));
      return;
    }
    for (const scan of scans) {
      const processButton = el("button", { className: "row-action", type: "button" }, ["Process"]);
      processButton.onclick = () => processScan(scan.id);
      const openButton = el("button", { className: "row-action", type: "button" }, ["Open"]);
      openButton.onclick = () => openScan(scan.id);
      root.appendChild(
        el("div", { className: "scan" }, [
          el("div", {}, [
            el("strong", {}, [scan.original_filename]),
            el("small", {}, [
              `${scan.status} · ${scan.page_type} · ${scan.register_date || "no date"}`,
            ]),
            ...(scan.processing_note
              ? [el("small", {}, [scan.processing_note])]
              : []),
          ]),
          el("div", {}, [processButton, openButton]),
        ]),
      );
    }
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
        {
          label: "Bucket",
          render: (row) =>
            `${row.bucket_label_en || "Roznamcha"} / ${row.bucket_label_ur || "روزنامچہ"}`,
        },
        {
          label: "Category / Dept",
          render: (row) =>
            `${row.category || "other"} · ${row.department || "general"}`,
        },
        { label: "Description", render: (row) => `${row.description_ur || ""} ${row.description_en || ""}`.trim() },
        { label: "Amount", render: (row) => (row.amount ? formatMoney(row.amount) : "") },
        { label: "Status", render: (row) => `${row.status_label_en} / ${row.status_label_ur}` },
        {
          label: "Actions",
          render: (row) => {
            if (row.posted_at) {
              return "Posted";
            }
            const acceptBtn = el(
              "button",
              { className: "row-action", type: "button" },
              ["Accept"],
            );
            acceptBtn.onclick = () => reviewScanRow(scanId, row.id, "accepted");
            const rejectBtn = el(
              "button",
              { className: "row-action", type: "button" },
              ["Reject"],
            );
            rejectBtn.onclick = () => reviewScanRow(scanId, row.id, "rejected");
            const postBtn = el(
              "button",
              { className: "row-action", type: "button" },
              ["Post"],
            );
            postBtn.onclick = () => postScanRow(scanId, row);
            return [acceptBtn, " ", rejectBtn, " ", postBtn];
          },
        },
      ],
      rows,
    );
  }

  async function reviewScanRow(scanId, rowId, nextStatus) {
    try {
      await api(`/api/v1/roznamcha/draft-rows/${rowId}/review/`, {
        method: "PATCH",
        body: JSON.stringify({ status: nextStatus }),
      });
      notice("Row review saved.");
      await openScan(scanId);
    } catch (error) {
      notice(error.message);
    }
  }

  async function postScanRow(scanId, row) {
    const accountId = $("post-account").value;
    if (!accountId) {
      notice("Please choose a cash account first.");
      return;
    }
    const payload = { account_id: Number(accountId) };
    if (row.entry_type === "expense") {
      payload.paid_amount = row.amount || "0";
    }
    try {
      await api(`/api/v1/roznamcha/draft-rows/${row.id}/post/`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      notice("Row posted to ledger.");
      await openScan(scanId);
      await loadRoznamchaPosted();
    } catch (error) {
      notice(error.message);
    }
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
