const state = {
  catalog: null,
  selectedCategory: "All",
  selectedProductId: null,
  nameEdited: false,
  hostPortEdited: false,
};

const els = {
  nodeCard: document.querySelector("#nodeCard"),
  refreshCatalog: document.querySelector("#refreshCatalog"),
  categoryBar: document.querySelector("#categoryBar"),
  catalogGrid: document.querySelector("#catalogGrid"),
  selectedTitle: document.querySelector("#selectedTitle"),
  accessPill: document.querySelector("#accessPill"),
  form: document.querySelector("#deployForm"),
  name: document.querySelector("#nameInput"),
  cpu: document.querySelector("#cpuInput"),
  memory: document.querySelector("#memoryInput"),
  disk: document.querySelector("#diskInput"),
  gpu: document.querySelector("#gpuInput"),
  hostPortField: document.querySelector("#hostPortField"),
  hostPort: document.querySelector("#hostPortInput"),
  hostPortHint: document.querySelector("#hostPortHint"),
  buildImageField: document.querySelector("#buildImageField"),
  buildImage: document.querySelector("#buildImageInput"),
  buildImageHint: document.querySelector("#buildImageHint"),
  vmFields: document.querySelector("#vmFields"),
  vmUser: document.querySelector("#vmUserInput"),
  sshKeyPath: document.querySelector("#sshKeyPathInput"),
  libvirtNetwork: document.querySelector("#libvirtNetworkInput"),
  generateButton: document.querySelector("#generateButton"),
  deployButton: document.querySelector("#deployButton"),
  statusDot: document.querySelector("#statusDot"),
  statusText: document.querySelector("#statusText"),
  warnings: document.querySelector("#warnings"),
  output: document.querySelector("#outputBlock"),
};

els.refreshCatalog.addEventListener("click", loadCatalog);
els.generateButton.addEventListener("click", generatePlan);
els.form.addEventListener("submit", deployWorkload);
els.name.addEventListener("input", () => {
  state.nameEdited = true;
});
els.hostPort.addEventListener("input", () => {
  state.hostPortEdited = true;
});

loadCatalog();

async function loadCatalog() {
  setStatus("busy", "Loading catalog");
  setButtonsDisabled(true);
  clearWarnings();

  try {
    const catalog = await apiGet("/api/catalog");
    state.catalog = catalog;
    state.selectedCategory = "All";
    state.selectedProductId = catalog.products[0]?.id ?? null;
    state.nameEdited = false;
    state.hostPortEdited = false;

    renderNode(catalog.computeNode);
    applyDefaults(catalog.defaults);
    renderCategories();
    renderCatalog();
    selectProduct(state.selectedProductId);
    setStatus("good", "Catalog ready");
  } catch (error) {
    setStatus("bad", "Catalog failed");
    els.output.textContent = error.message;
  } finally {
    setButtonsDisabled(false);
  }
}

function renderNode(node) {
  els.nodeCard.innerHTML = `
    <span>Compute node</span>
    <strong>${escapeHtml(node.user)}@${escapeHtml(node.host)}</strong>
    <small>${escapeHtml(node.remotePath)}</small>
  `;
}

function applyDefaults(defaults) {
  els.cpu.value = defaults.cpu;
  els.memory.value = defaults.memory;
  els.disk.value = defaults.disk;
  els.gpu.value = defaults.gpu;
  els.hostPort.value = defaults.hostPort;
  els.vmUser.value = defaults.vmUser;
  els.sshKeyPath.value = defaults.sshPublicKeyPath;
  els.libvirtNetwork.value = defaults.libvirtNetwork;
}

function renderCategories() {
  const categories = ["All", ...state.catalog.categories];
  els.categoryBar.innerHTML = categories
    .map((category) => {
      const active = category === state.selectedCategory ? " active" : "";
      return `<button class="category-button${active}" type="button" data-category="${escapeHtml(category)}">${escapeHtml(category)}</button>`;
    })
    .join("");

  for (const button of els.categoryBar.querySelectorAll("button")) {
    button.addEventListener("click", () => {
      state.selectedCategory = button.dataset.category;
      renderCategories();
      renderCatalog();
    });
  }
}

function renderCatalog() {
  const products = filteredProducts();
  els.catalogGrid.innerHTML = products.map(productCard).join("");

  for (const card of els.catalogGrid.querySelectorAll(".product-card")) {
    card.addEventListener("click", () => selectProduct(card.dataset.productId));
  }
}

function filteredProducts() {
  if (state.selectedCategory === "All") {
    return state.catalog.products;
  }
  return state.catalog.products.filter((product) => product.category === state.selectedCategory);
}

function productCard(product) {
  const active = product.id === state.selectedProductId ? " active" : "";
  const service = product.servicePort ? `Port ${product.servicePort}` : accessLabel(product.accessType);
  const gpu = product.gpuSupported ? "GPU ready" : "No GPU";

  return `
    <button class="product-card${active}" type="button" data-product-id="${escapeHtml(product.id)}" style="--accent: var(--${escapeHtml(product.accent)})">
      <span class="tag">${escapeHtml(product.category)}</span>
      <h3>${escapeHtml(product.name)}</h3>
      <p>${escapeHtml(product.description)}</p>
      <div class="product-meta">
        <span class="tag">${escapeHtml(product.deploymentType)}</span>
        <span class="tag">${escapeHtml(service)}</span>
        <span class="tag">${escapeHtml(gpu)}</span>
      </div>
    </button>
  `;
}

function selectProduct(productId) {
  const product = getProduct(productId);
  if (!product) {
    return;
  }

  state.selectedProductId = product.id;
  els.selectedTitle.textContent = product.name;
  els.accessPill.textContent = accessLabel(product.accessType);

  if (!state.nameEdited) {
    els.name.value = suggestedName(product);
  }

  els.cpu.step = product.deploymentType === "vm" ? "1" : "0.1";
  els.vmFields.hidden = product.deploymentType !== "vm";

  els.hostPortField.hidden = !product.requiresHostPort;
  els.hostPort.required = product.requiresHostPort;
  if (product.requiresHostPort && !state.hostPortEdited) {
    els.hostPort.value = product.defaultHostPort ?? state.catalog.defaults.hostPort;
  }
  els.hostPortHint.textContent = product.requiresHostPort
    ? `Maps host port to container port ${product.servicePort}.`
    : "No host port is needed for this product.";

  els.buildImageField.hidden = !(product.deploymentType === "container" && product.requiresBuild);
  els.buildImage.disabled = !product.buildable;
  els.buildImage.checked = product.buildable && product.requiresBuild;
  els.buildImageHint.textContent = product.buildable
    ? `${product.buildCommand} runs before deployment when checked.`
    : "This product is not registered in tools/build_image.py.";

  els.gpu.disabled = !product.gpuSupported;
  if (!product.gpuSupported) {
    els.gpu.value = "0";
  }

  renderCatalog();
  clearWarnings();
  els.output.textContent = productSummary(product);
}

async function generatePlan() {
  const product = getProduct(state.selectedProductId);
  if (!product) {
    return;
  }

  setStatus("busy", "Generating plan");
  setButtonsDisabled(true);
  clearWarnings();

  try {
    const data = await apiPost("/api/generate", formPayload());
    renderWarnings(data.warnings);
    const buildLines = data.buildCommand ? ["", "Build:", data.buildCommand] : [];
    els.output.textContent = [
      data.python,
      ...buildLines,
      "",
      "Request:",
      JSON.stringify(data.request, null, 2),
      "",
      "Product:",
      `${data.product.name} (${data.product.image})`,
    ].join("\n");
    setStatus("good", "Plan generated");
  } catch (error) {
    setStatus("bad", "Generate failed");
    els.output.textContent = error.message;
  } finally {
    setButtonsDisabled(false);
  }
}

async function deployWorkload(event) {
  event.preventDefault();
  const product = getProduct(state.selectedProductId);
  if (!product) {
    return;
  }

  setStatus("busy", "Deploying");
  setButtonsDisabled(true);
  clearWarnings();
  els.output.textContent = "Deployment started. This can take a while if the compute node needs to create or start resources.";

  try {
    const data = await apiPost("/api/deploy", formPayload());
    renderWarnings(data.warnings);
    const buildLine = data.build?.status === "built" ? `Build: ${data.build.image}` : "Build: skipped";
    els.output.textContent = [
      "Deployment complete",
      "",
      buildLine,
      "",
      `${data.access.label}:`,
      data.access.command,
      "",
      "Result:",
      JSON.stringify(data.deployment, null, 2),
    ].join("\n");
    setStatus("good", "Deployed");
  } catch (error) {
    setStatus("bad", "Deploy failed");
    els.output.textContent = error.message;
  } finally {
    setButtonsDisabled(false);
  }
}

function formPayload() {
  return {
    productId: state.selectedProductId,
    name: els.name.value,
    cpu: els.cpu.value,
    memory: els.memory.value,
    disk: els.disk.value,
    gpu: els.gpu.value,
    hostPort: els.hostPort.value,
    buildImage: els.buildImage.checked,
    vmUser: els.vmUser.value,
    sshPublicKeyPath: els.sshKeyPath.value,
    libvirtNetwork: els.libvirtNetwork.value,
  };
}

function getProduct(productId) {
  return state.catalog?.products.find((product) => product.id === productId);
}

function suggestedName(product) {
  const suffix = product.deploymentType === "vm" ? "vm" : "node";
  return `${product.slug}-${suffix}-1`.replace(/[^A-Za-z0-9_.-]/g, "-");
}

function productSummary(product) {
  const lines = [
    product.description,
    "",
    `Type: ${product.deploymentType}`,
    `Image: ${product.image}`,
  ];
  if (product.dockerfile) {
    lines.push(`Dockerfile: ${product.dockerfile}`);
  }
  if (product.servicePort) {
    lines.push(`Service port: ${product.servicePort}`);
  }
  if (product.defaultHostPort) {
    lines.push(`Default host port: ${product.defaultHostPort}`);
  }
  if (product.volumeMountPath) {
    lines.push(`Volume mount: ${product.volumeMountPath}`);
  }
  if (product.requiresBuild) {
    lines.push(`Build: ${product.buildCommand ?? "manual build required"}`);
  }
  if (!product.gpuSupported) {
    lines.push("GPU: not supported by this product in CloudLab");
  }
  return lines.join("\n");
}

function accessLabel(accessType) {
  return {
    "ssh": "SSH",
    "ssh-jump": "SSH Jump",
    "tcp": "TCP Service",
    "logs": "Logs",
  }[accessType] ?? "Service";
}

function setStatus(kind, text) {
  els.statusDot.className = `status-dot ${kind}`;
  els.statusText.textContent = text;
}

function setButtonsDisabled(disabled) {
  els.generateButton.disabled = disabled;
  els.deployButton.disabled = disabled;
  els.refreshCatalog.disabled = disabled;
}

function renderWarnings(warnings = []) {
  els.warnings.innerHTML = warnings
    .map((warning) => `<div class="warning">${escapeHtml(warning)}</div>`)
    .join("");
}

function clearWarnings() {
  els.warnings.innerHTML = "";
}

async function apiGet(path) {
  const response = await fetch(path);
  return readApiResponse(response);
}

async function apiPost(path, payload) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return readApiResponse(response);
}

async function readApiResponse(response) {
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || `Request failed with HTTP ${response.status}`);
  }
  return data;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}
