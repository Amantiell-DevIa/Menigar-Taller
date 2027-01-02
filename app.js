/* MENIGAR — Navigation, guided discovery and catalogue search.
 * Search finds documented information; it never determines a diagnosis or a price.
 * No third-party tracking, fake form submission or destructive source transformation.
 */
(() => {
  'use strict';
  // The services page loads the catalogue only when someone searches (useCatalogue below).
  let all = Array.isArray(window.MENIGAR_CATALOG) ? window.MENIGAR_CATALOG : [];
  let families = Array.isArray(window.MENIGAR_FAMILIES) ? window.MENIGAR_FAMILIES : [];
  const collator = new Intl.Collator('es', { numeric: true, sensitivity: 'base' });
  const normalize = value => String(value || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
  const compact = value => normalize(value).replace(/\s/g, '');
  const escape = value => String(value || '').replace(/[&<>"']/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]));
  const unique = values => [...new Set(values.filter(Boolean))].sort(collator.compare);
  let familyByKey = new Map(families.map(family => [family.key, family]));
  let recordsById = new Map(all.map(record => [record.uid, record]));
  const genericBrand = value => /^(otras?|otros?|varios?|multimarca|general|todas? las marcas|sin marca)$/i.test(String(value || '').trim());
  let brands = unique(all.map(record => record.brand).filter(value => !genericBrand(value)));
  const findBrand = value => brands.find(brand => normalize(brand) === normalize(value)) || '';
  const validFamily = value => familyByKey.has(value) ? value : '';
  // A ficha keeps its WordPress address, such as /reparacion-cuadro-instrumentos/bmw/serie-3/.
  const safeLocal = value => /^\/(?:[a-z0-9_-]+\/){1,4}$/.test(value || '') ? value : '/servicios/';
  const isSafeDirectPath = value => /^\/(?!\/)[a-z0-9/_-]+(?:\?[a-z0-9_=&%.+-]*)?$/i.test(String(value || ''));
  const icon = name => {
    const paths = {
      cuadro:'<path d="M3 17a9 9 0 1 1 18 0M5 17h14M12 12l4-4M6 9l1 1M12 5v2M18 9l-1 1"/>',
      abs:'<circle cx="12" cy="12" r="7"/><path d="M3 8c-2 2-2 6 0 8M21 8c2 2 2 6 0 8M10 9v6M14 9v6M10 12h4"/>',
      display:'<rect x="3" y="5" width="18" height="13" rx="2"/><path d="M7 9h4M7 13h9M7 21h10"/>',
      multimedia:'<rect x="3" y="4" width="18" height="15" rx="2"/><path d="M8 8h8v5H8zM8 16h8M11 22h2"/>',
      cambio:'<circle cx="7" cy="6" r="2"/><circle cx="17" cy="6" r="2"/><circle cx="17" cy="18" r="2"/><path d="M7 8v8h10M17 8v8M12 6v10"/>',
      palanca:'<rect x="9" y="3" width="6" height="6" rx="2"/><path d="M12 9v9M8 18h8l3 3H5l3-3Z"/>',
      bluetooth:'<path d="m8 7 9 10-5 4V3l5 4L8 17M4 10c-1 1-1 3 0 4M21 8c2 2 2 6 0 8"/>',
      ecu:'<rect x="5" y="5" width="14" height="14" rx="2"/><path d="M9 9h6v6H9zM9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/>',
      clima:'<path d="M12 3v18M4 7l16 10M4 17 20 7M9 5l3 3 3-3M9 19l3-3 3 3M5 10l4-1-1-4M16 19l-1-4 4-1M5 14l4 1-1 4M16 5l-1 4 4 1"/>',
      bsi:'<rect x="5" y="4" width="14" height="16" rx="2"/><path d="m13 7-4 6h4l-2 4 5-7h-4l1-3Z"/>',
      inmo:'<circle cx="8" cy="9" r="4"/><path d="m11 12 8 8M16 17l3-3M14 15l2-2"/>'
    };
    return '<svg viewBox="0 0 24 24" aria-hidden="true">' + (paths[name] || paths.ecu) + '</svg>';
  };
  const modelGroupsFor = record => (record.modelGroups || []).filter(group => group.vehicleModel !== false);
  // Editorial pilot, reviewed against sourceSections/modelGroups on 17-10-2026.
  // These relations organise documented sections. They do NOT assert that a part,
  // symptom, reference or generation is compatible with another generation.
  // Names and original anchors must both still exist or the relation is ignored.
  const MODEL_FAMILIES = Object.freeze([
    { brand: 'Mazda', model: '3', records: {
      'main-2942': [
        { model: '3 BK', anchor: 'detalle-6' },
        { model: '3 BM', anchor: 'detalle-17' }
      ],
      'main-712': [
        { model: '3 BK-BL', anchor: 'detalle-27' },
        { model: '3 BM', anchor: 'detalle-29' },
        { model: '3 BP', anchor: 'detalle-31' }
      ]
    }, source: 'modelGroups and sourceSections of main-2942 and main-712', reviewed: '2026-10-17' }
  ]);
  const modelFamilyFor = (record, model) => MODEL_FAMILIES.find(family => normalize(record.brand) === normalize(family.brand) && normalize(model) === normalize(family.model) && family.records[record.uid]);
  const familyGroupsFor = (record, model) => {
    const family = modelFamilyFor(record, model);
    if (!family) return [];
    return family.records[record.uid].map(reviewed => modelGroupsFor(record).find(group => normalize(group.model) === normalize(reviewed.model) && group.anchor === reviewed.anchor)).filter(Boolean);
  };
  const documentedModels = record => {
    const labels = new Map();
    [record.model, ...(record.coveredModels || []), ...modelGroupsFor(record).flatMap(group => [group.model, ...(group.modelAliases || [])])].filter(Boolean).forEach(model => {
      if (!labels.has(normalize(model))) labels.set(normalize(model), model);
    });
    return [...labels.values()];
  };
  const modelsFor = (brand, component = '') => {
    const labels = new Map();
    const records = all.filter(record => !brand || normalize(record.brand) === normalize(brand));
    // Keep the combined heading as evidence and as an existing URL value, while
    // letting a person choose each explicitly named vehicle individually.
    const combinedHeadings = new Set(records.flatMap(record => modelGroupsFor(record).filter(group => new Set((group.modelAliases || []).map(normalize)).size > 1).map(group => normalize(group.model))));
    records.forEach(record => {
      documentedModels(record).filter(model => !combinedHeadings.has(normalize(model))).forEach(model => {
        const key = normalize(model);
        if (!labels.has(key)) labels.set(key, model);
      });
    });
    if (!component) return [...labels.values()].sort(collator.compare);
    const allowed = new Set();
    records.filter(record => record.componentKey === component).forEach(record => {
      documentedModels(record).filter(model => !combinedHeadings.has(normalize(model))).forEach(model => allowed.add(normalize(model)));
    });
    return [...allowed].map(key => labels.get(key)).filter(Boolean).sort(collator.compare);
  };
  const brandsForComponent = component => component
    ? unique(all.filter(record => record.componentKey === component).map(record => record.brand).filter(value => !genericBrand(value)))
    : brands;
  const brandLogoUrl = value => {
    const matched = findBrand(value);
    if (!matched) return '';
    return '/assets/logos/' + normalize(matched).replace(/\s+/g, '-') + '.webp';
  };
  const proseTitle = text => String(text || '').split(' ').map(word => word && word === word.toUpperCase() ? word : word.toLowerCase()).join(' ');
  const literalPhrase = (text, phrase) => (' ' + normalize(text) + ' ').includes(' ' + normalize(phrase) + ' ');
  const titleModelCache = new Map();
  const titleModelsFor = record => {
    if (!titleModelCache.has(record.uid)) titleModelCache.set(record.uid, modelsFor(record.brand).filter(model => literalPhrase(record.title, model)));
    return titleModelCache.get(record.uid);
  };
  const vehicleMatch = (record, brand, model) => {
    if (brand && normalize(record.brand) !== normalize(brand)) return 'none';
    if (!model) return 'unfiltered';
    if (familyGroupsFor(record, model).length) return 'model-family';
    const known = documentedModels(record);
    if (known.some(value => normalize(value) === normalize(model))) return 'documented';
    if (record.model) return 'none';
    // Some legacy records lack model metadata although their title names a car.
    // Literal title evidence can exclude another model; it never certifies a fit.
    const titleModels = titleModelsFor(record);
    if (titleModels.length && !titleModels.some(value => normalize(value) === normalize(model))) return 'none';
    // A general page can help a person review variants, without confirming their car.
    if (record.isAggregator && modelGroupsFor(record).length) return 'brand-only';
    if (known.length) return 'none';
    return 'brand-only';
  };
  const withVehicle = (record, brand, model) => ['unfiltered', 'documented', 'model-family'].includes(vehicleMatch(record, brand, model));
  const modelGroupFor = (record, model) => model ? modelGroupsFor(record).find(group => [group.model, ...(group.modelAliases || [])].some(value => normalize(value) === normalize(model))) : null;
  const modelAnchor = group => {
    const anchor = group?.anchor || (group?.model ? 'modelo-' + normalize(group.model).replace(/ /g, '-') : '');
    return /^[a-z0-9][a-z0-9_-]*$/i.test(anchor) ? '#' + anchor : '';
  };
  const options = (select, entries, placeholder, selected = '') => {
    if (!select) return;
    select.replaceChildren(new Option(placeholder, ''));
    entries.forEach(entry => {
      const value = typeof entry === 'string' ? entry : entry.value;
      const label = typeof entry === 'string' ? entry : entry.label;
      select.add(new Option(label, value, false, value === selected));
    });
    if (![...select.options].some(option => option.value === selected)) select.value = '';
  };
  const familyOptions = records => {
    const keys = new Set(records.map(record => record.componentKey));
    return families.filter(family => keys.has(family.key)).map(family => ({ value: family.key, label: family.name }));
  };
  const familiesForBrand = brand => familyOptions(findBrand(brand) ? all.filter(record => normalize(record.brand) === normalize(brand)) : all);
  const newSearchParams = state => {
    const params = new URLSearchParams();
    if (state.q) params.set('q', state.q);
    if (state.brand) params.set('marca', state.brand);
    if (state.model) params.set('modelo', state.model);
    if (state.component) params.set('pieza', state.component);
    if (state.page > 1) params.set('pagina', String(state.page));
    return params;
  };
  const copyQueryContext = (params, state, uid, ranking) => {
    if (!state.q) return;
    // Keep the visitor's words even when they are not a complete identifier.
    params.set('consulta', state.q);
    // Only a complete match in this particular record can populate a typed field.
    // The value remains the visitor's declaration, not a technical confirmation.
    if (ranking?.record?.uid !== uid) return;
    if (ranking.matchKind === 'reference-exact') params.set('referencia', state.q);
    if (ranking.matchKind === 'dtc-exact') params.set('codigo', state.q);
  };
  const consultUrl = (state = {}, uid = '', symptom = '', ranking = null) => {
    const params = new URLSearchParams({ tipo: 'consulta' });
    if (uid) params.set('pieza', uid);
    if (state.brand) params.set('marca', state.brand);
    if (state.model) params.set('modelo', state.model);
    if (state.component) params.set('familia', state.component);
    copyQueryContext(params, state, uid, ranking);
    if (symptom) params.set('sintoma', symptom);
    return '/solicitud.html?' + params.toString();
  };
  // The visitor's search (vehicle, piece family, typed words) travels with the link to a ficha, so the ficha's
  // own «Consultar» keeps it. What the link already names (a variant's own model) is never replaced.
  const withContext = (href, params) => {
    const [path, hash = ''] = href.split('#');
    const [base, query = ''] = path.split('?');
    const merged = new URLSearchParams(query);
    params.forEach((value, key) => { if (!merged.has(key)) merged.set(key, value); });
    const text = merged.toString();
    return base + (text ? '?' + text : '') + (hash ? '#' + hash : '');
  };

  function setupNavigation() {
    const toggle = document.querySelector('.menu-toggle');
    const nav = document.getElementById('site-nav');
    if (toggle && nav) {
      const toggleLabel = toggle.querySelector('span') || toggle;
      const close = returnFocus => {
        nav.classList.remove('is-open');
        toggle.setAttribute('aria-expanded', 'false');
        toggleLabel.textContent = 'Menú';
        if (returnFocus) toggle.focus();
      };
      toggle.addEventListener('click', () => {
        const opening = toggle.getAttribute('aria-expanded') !== 'true';
        toggle.setAttribute('aria-expanded', String(opening));
        toggleLabel.textContent = opening ? 'Cerrar' : 'Menú';
        nav.classList.toggle('is-open', opening);
      });
      nav.addEventListener('click', event => { if (event.target.closest('a')) close(false); });
      document.addEventListener('keydown', event => { if (event.key === 'Escape' && nav.classList.contains('is-open')) close(true); });
      document.addEventListener('click', event => { if (nav.classList.contains('is-open') && !event.target.closest('.site-header')) close(false); });
      window.addEventListener('resize', () => { if (window.innerWidth > 860) close(false); });
    }
    document.querySelectorAll('[data-current-year]').forEach(element => { element.textContent = String(new Date().getFullYear()); });
    if (['localhost', '127.0.0.1', '::1'].includes(location.hostname) && !document.querySelector('.local-preview-note')) {
      const note = document.createElement('div');
      note.className = 'local-preview-note';
      note.textContent = 'Versión de revisión · No publicada';
      document.querySelector('.site-header')?.after(note);
    }
  }

  // Build once; preserve the complete source values and rank before pagination.
  let prepared = null;
  const useCatalogue = () => {
    all = Array.isArray(window.MENIGAR_CATALOG) ? window.MENIGAR_CATALOG : [];
    families = Array.isArray(window.MENIGAR_FAMILIES) ? window.MENIGAR_FAMILIES : [];
    familyByKey = new Map(families.map(family => [family.key, family]));
    recordsById = new Map(all.map(record => [record.uid, record]));
    brands = unique(all.map(record => record.brand).filter(value => !genericBrand(value)));
    prepared = null;
    titleModelCache.clear();
  };
  const prepare = () => prepared ||= all.map(record => {
    const references = (record.references || []).map(value => ({ raw: value, normalized: compact(value) }));
    const codes = (record.dtcCodes || []).map(value => ({ raw: value, normalized: compact(value) }));
    const title = normalize([record.title, record.brand, record.model, record.variant].join(' '));
    const symptoms = normalize((record.symptoms || []).join(' '));
    const text = normalize([record.componentName, record.description, record.title, record.brand, record.model, record.variant, ...documentedModels(record), ...(record.symptoms || [])].join(' '));
    return { record, references, codes, title, symptoms, text };
  });
  const STOPWORDS = new Set(['de', 'la', 'el', 'los', 'las', 'del', 'en', 'un', 'una', 'mi', 'me', 'se', 'que', 'con', 'por', 'para', 'y']);
  function rankRecord(entry, query) {
    if (!query) return { score: entry.record.isAggregator ? 8 : 10, match: '', matchValue: '' };
    const normalized = normalize(query);
    const collapsed = compact(query);
    if (!normalized || !collapsed) return null;
    const exactReference = entry.references.find(reference => reference.normalized === collapsed);
    if (exactReference) return { score: 10000, match: 'Referencia coincidente', matchValue: exactReference.raw, matchKind: 'reference-exact' };
    const exactCode = entry.codes.find(code => code.normalized === collapsed);
    if (exactCode) return { score: 9000, match: 'Código de avería documentado', matchValue: exactCode.raw, matchKind: 'dtc-exact' };
    const partialReference = collapsed.length >= 4 ? entry.references.find(reference => reference.normalized.includes(collapsed)) : null;
    if (partialReference) return { score: 5000, match: 'Coincidencia parcial de referencia', matchValue: partialReference.raw };
    const partialCode = collapsed.length >= 4 ? entry.codes.find(code => code.normalized.includes(collapsed)) : null;
    if (partialCode) return { score: 4000, match: 'Coincidencia parcial de código', matchValue: partialCode.raw };
    const tokens = normalized.split(' ').filter(token => !STOPWORDS.has(token));
    if (!tokens.length) return null;
    const equivalents = { apagado: ['apagado', 'apaga', 'apagada', 'enciende'], apagada: ['apagada', 'apaga', 'apagado', 'enciende'], burbuja: ['burbuja', 'burbujas'], burbujas: ['burbuja', 'burbujas'], pantalla: ['pantalla', 'display'], centralita: ['centralita', 'ecu'], kilometros: ['kilometros', 'cuentakilometros', 'odometro'] };
    const tokenMatches = tokens.every(token => (equivalents[token] || [token]).some(term => entry.text.includes(term)));
    if (!tokenMatches) return null;
    let score = tokens.reduce((total, token) => total + (entry.title.includes(token) ? 80 : entry.symptoms.includes(token) ? 55 : 25), 0);
    if (entry.title.includes(normalized)) score += 500;
    if (entry.symptoms.includes(normalized)) score += 250;
    if (entry.record.isAggregator) score -= 15;
    return { score, match: 'Servicio relacionado', matchValue: '' };
  }
  const rankedResults = (query, filters, matchVehicle) => prepare().filter(entry => matchVehicle(entry.record, filters.brand || '', filters.model || '') && (!filters.component || entry.record.componentKey === filters.component)).map(entry => {
    const ranking = rankRecord(entry, query);
    return ranking ? { ...ranking, record: entry.record, vehicleMatch: vehicleMatch(entry.record, filters.brand || '', filters.model || '') } : null;
  }).filter(Boolean).sort((a, b) => b.score - a.score || collator.compare(a.record.title, b.record.title) || collator.compare(a.record.uid, b.record.uid));
  // Exposed for meaningful integration verification without duplicating the algorithm.
  window.MENIGAR_SEARCH = {
    normalize,
    modelsFor,
    vehicleMatch,
    familyGroupsFor,
    search: (query, filters = {}) => rankedResults(query, filters, withVehicle),
    brandOptions: (query, filters = {}) => filters.model && filters.brand ? rankedResults(query, filters, (record, brand, model) => vehicleMatch(record, brand, model) === 'brand-only') : [],
    getById: uid => recordsById.get(uid)
  };

  // Specialty hubs live as lightweight static HTML inside /servicios/, so opening Cuadros, ABS or
  // any main specialty renders immediately (0 ms) with its video, recurring services and brand logos
  // without dumping hundreds of cards or waiting for the 3.45 MB catalogue to arrive.
  function createHubController() {
    const hubs = [...document.querySelectorAll('.s-hub[data-hub]')];
    const hubByKey = new Map(hubs.map(node => [node.dataset.hub, node]));
    const breadcrumbs = document.getElementById('catalog-breadcrumbs');
    const eyebrow = document.getElementById('catalog-eyebrow');
    const heading = document.getElementById('catalog-heading');
    const lead = document.getElementById('catalog-lead');
    const searchBox = document.getElementById('catalog-search-box');
    const queryInput = document.getElementById('catalog-query');
    const introLinks = document.getElementById('catalog-intro-links');
    const brandStep = document.getElementById('catalog-brand-step');
    const modelStep = document.getElementById('catalog-model-step');
    const specialtyMeta = new Map();
    document.querySelectorAll('#catalog-showcase a.s-family').forEach(link => {
      const href = link.getAttribute?.('href') || link.href || '';
      const match = href.match(/[?&]pieza=([a-z0-9_-]+)/i);
      if (!match) return;
      const media = link.querySelector?.('.s-family-media');
      const textEl = link.querySelector?.('.s-family-text');
      specialtyMeta.set(match[1], {
        mediaHtml: media ? media.innerHTML : '',
        text: textEl ? textEl.textContent : ''
      });
    });
    const defaultTitle = typeof document.title === 'string' ? document.title : '';
    const defaults = {
      breadcrumbs: breadcrumbs ? breadcrumbs.innerHTML : '',
      eyebrow: eyebrow ? eyebrow.innerHTML : '',
      heading: heading ? heading.textContent : '',
      lead: lead ? lead.textContent : '',
      placeholder: queryInput ? (queryInput.placeholder || '') : '',
      links: introLinks ? introLinks.innerHTML : ''
    };

    const pauseVideos = exceptKey => {
      hubs.forEach(hub => {
        if (hub.dataset.hub === exceptKey) return;
        hub.querySelectorAll('video').forEach(video => { try { video.pause(); } catch (_) {} });
      });
    };

    const headingWithLogo = (text, brandName) => {
      if (!heading) return;
      const logo = brandName ? brandLogoUrl(brandName) : '';
      if (logo && typeof heading.innerHTML === 'string') {
        heading.innerHTML =
          '<span class="s-heading-brand"><span class="s-heading-logo"><img src="' + escape(logo) + '" alt="" width="40" height="40" decoding="async"></span>' +
          '<span>' + escape(text) + '</span></span>';
      } else {
        heading.textContent = text;
      }
    };

    const syncIntro = (state = {}, opts = {}) => {
      const hub = state.component ? hubByKey.get(state.component) : null;
      const key = hub ? hub.dataset.hub : '';
      const hubTitle = hub ? (hub.dataset.hubTitle || '') : '';
      const hubMeta = hub ? (hub.dataset.hubMeta || '') : '';
      const hubLead = hub ? (hub.dataset.hubLead || '') : '';
      const hubPlaceholder = hub ? (hub.dataset.hubPlaceholder || '') : '';
      const entryFlow = opts.entryFlow === 'brand' ? 'brand' : 'piece';

      if (opts.inBrandStep && state.brand) {
        const famCount = Number(opts.familyCount) || 0;
        if (breadcrumbs) {
          breadcrumbs.innerHTML =
            '<a href="/">Inicio</a><span aria-hidden="true">/</span>' +
            '<a href="/servicios/" data-show-showcase>Servicios</a><span aria-hidden="true">/</span>' +
            '<span>' + escape(state.brand) + '</span>';
        }
        if (eyebrow) {
          eyebrow.innerHTML = famCount
            ? 'Marca · <strong>' + famCount + (famCount === 1 ? ' especialidad' : ' especialidades') + '</strong>'
            : 'Marca seleccionada';
        }
        if (heading) headingWithLogo(state.brand, state.brand);
        if (lead) lead.textContent = 'Elige la pieza que falla en tu ' + state.brand + ' para ver solo sus modelos y servicios.';
        if (searchBox) searchBox.hidden = true;
        if (introLinks) {
          introLinks.hidden = false;
          introLinks.innerHTML = '<a href="/servicios/" data-show-showcase>← Elegir otra marca</a>';
        }
        if (defaultTitle) document.title = state.brand + ' · Servicios | MENIGAR';
        return;
      }

      if (!hub && state.brand && state.component && !state.q) {
        const famName = familyByKey.get(state.component)?.name || state.component;
        const brandHref = '/servicios/?' + newSearchParams({ brand: state.brand }).toString();
        if (breadcrumbs) {
          breadcrumbs.innerHTML =
            '<a href="/">Inicio</a><span aria-hidden="true">/</span>' +
            '<a href="/servicios/" data-show-showcase>Servicios</a><span aria-hidden="true">/</span>' +
            '<a href="' + escape(brandHref) + '" data-back-to-brand-step="' + escape(state.brand) + '">' + escape(state.brand) + '</a><span aria-hidden="true">/</span>' +
            '<span>' + escape(famName) + '</span>';
        }
        if (eyebrow) eyebrow.textContent = state.brand + ' · ' + famName;
        if (heading) headingWithLogo(state.brand, state.brand);
        if (lead) lead.textContent = 'Servicios de ' + proseTitle(famName) + ' disponibles para ' + state.brand + '.';
        if (searchBox) searchBox.hidden = true;
        if (introLinks) {
          introLinks.hidden = false;
          introLinks.innerHTML =
            '<a href="' + escape(brandHref) + '" data-back-to-brand-step="' + escape(state.brand) + '">← Cambiar pieza de ' + escape(state.brand) + '</a>' +
            '<a href="/servicios/" data-show-showcase>Cambiar marca</a>';
        }
        if (defaultTitle) document.title = famName + ' ' + state.brand + ' | MENIGAR';
        return;
      }

      if (!hub) {
        if (breadcrumbs) breadcrumbs.innerHTML = defaults.breadcrumbs;
        if (eyebrow) eyebrow.innerHTML = defaults.eyebrow;
        if (heading) heading.textContent = defaults.heading;
        if (lead) lead.textContent = defaults.lead;
        if (searchBox) searchBox.hidden = false;
        if (queryInput) queryInput.placeholder = defaults.placeholder;
        if (introLinks) { introLinks.innerHTML = ''; introLinks.hidden = true; }
        if (defaultTitle) document.title = defaultTitle;
        return;
      }
      const inHub = !state.brand && !state.model && !state.q;
      const inModelStep = Boolean(opts.inModelStep);
      const hasModelsStep = Boolean(opts.hasModelsStep);
      const guidedClean = !state.q && (inModelStep || Boolean(state.brand));
      const brandStepHref = state.brand ? '/servicios/?' + newSearchParams({ brand: state.brand }).toString() : '/servicios/';

      if (breadcrumbs) {
        let crumb =
          '<a href="/">Inicio</a><span aria-hidden="true">/</span>' +
          '<a href="/servicios/" data-show-showcase>Servicios</a><span aria-hidden="true">/</span>';
        if (inHub) {
          crumb += '<span>' + escape(hubTitle) + '</span>';
        } else if (entryFlow === 'brand' && state.brand) {
          crumb += '<a href="' + escape(brandStepHref) + '" data-back-to-brand-step="' + escape(state.brand) + '">' + escape(state.brand) + '</a>';
          crumb += '<span aria-hidden="true">/</span>';
          crumb += state.model && hasModelsStep
            ? '<a href="/servicios/?' + escape(newSearchParams({ component: key, brand: state.brand }).toString()) + '" data-back-to-brand="' + escape(state.brand) + '">' + escape(hubTitle) + '</a>'
            : '<span>' + escape(hubTitle) + '</span>';
          if (state.model) {
            crumb += '<span aria-hidden="true">/</span><span>' + escape(state.model) + '</span>';
          }
        } else {
          crumb += '<a href="/servicios/?pieza=' + escape(key) + '" data-back-to-hub="' + escape(key) + '">' + escape(hubTitle) + '</a>';
          if (state.brand) {
            crumb += '<span aria-hidden="true">/</span>';
            crumb += state.model && hasModelsStep
              ? '<a href="/servicios/?' + escape(newSearchParams({ component: key, brand: state.brand }).toString()) + '" data-back-to-brand="' + escape(state.brand) + '">' + escape(state.brand) + '</a>'
              : '<span>' + escape(state.brand) + '</span>';
          }
          if (state.model) {
            crumb += '<span aria-hidden="true">/</span><span>' + escape(state.model) + '</span>';
          }
        }
        breadcrumbs.innerHTML = crumb;
      }
      if (eyebrow) {
        eyebrow.innerHTML = inHub
          ? 'Especialidad · <strong>' + escape(hubMeta) + '</strong>'
          : entryFlow === 'brand' && state.brand
            ? escape(state.brand) + ' · ' + escape(hubTitle)
            : 'Especialidad · ' + escape(hubTitle);
      }
      if (heading) {
        if (inHub) heading.textContent = hubTitle;
        else if (state.brand && state.model) headingWithLogo(state.brand + ' ' + state.model, state.brand);
        else if (state.brand) headingWithLogo(state.brand, state.brand);
        else heading.textContent = hubTitle;
      }
      if (lead) {
        const hubProse = proseTitle(hubTitle);
        if (inHub) lead.textContent = hubLead;
        else if (inModelStep) lead.textContent = 'Elige el modelo de tu ' + state.brand + ' para ver solo los servicios de ' + hubProse + ' de tu vehículo.';
        else if (state.brand && state.model) lead.textContent = 'Servicios de ' + hubProse + ' para ' + state.brand + ' ' + state.model + '.';
        else if (state.brand) lead.textContent = 'Servicios de ' + hubProse + ' disponibles para ' + state.brand + '.';
        else lead.textContent = hubLead;
      }
      // Inside Step 2/3 (guided brand/model choice and exact vehicle results), hide the generic
      // catalog search bar so there are no competing inputs or off-vehicle searches.
      if (searchBox) searchBox.hidden = guidedClean;
      if (queryInput) {
        queryInput.placeholder = state.brand
          ? 'Referencia o modelo de ' + state.brand
          : hubPlaceholder;
      }
      if (introLinks) {
        if (inHub) {
          introLinks.innerHTML = '';
          introLinks.hidden = true;
        } else if (state.model && hasModelsStep && !state.q) {
          introLinks.hidden = false;
          const secondLink = entryFlow === 'brand'
            ? '<a href="' + escape(brandStepHref) + '" data-back-to-brand-step="' + escape(state.brand) + '">Cambiar pieza de ' + escape(state.brand) + '</a>'
            : '<a href="/servicios/?pieza=' + escape(key) + '" data-back-to-hub="' + escape(key) + '">Cambiar marca</a>';
          introLinks.innerHTML =
            '<a href="/servicios/?' + escape(newSearchParams({ component: key, brand: state.brand }).toString()) + '" data-back-to-brand="' + escape(state.brand) + '">← Elegir otro modelo de ' + escape(state.brand) + '</a>' +
            secondLink;
        } else if (entryFlow === 'brand' && state.brand) {
          introLinks.hidden = false;
          introLinks.innerHTML =
            '<a href="' + escape(brandStepHref) + '" data-back-to-brand-step="' + escape(state.brand) + '">← Cambiar pieza de ' + escape(state.brand) + '</a>' +
            '<a href="/servicios/?pieza=' + escape(key) + '" data-back-to-hub="' + escape(key) + '">Cambiar marca</a>';
        } else {
          introLinks.hidden = false;
          const secondLink = state.brand
            ? '<a href="' + escape(brandStepHref) + '" data-back-to-brand-step="' + escape(state.brand) + '">Otras piezas de ' + escape(state.brand) + '</a>'
            : '<a href="/servicios/" data-show-showcase>Cambiar especialidad</a>';
          introLinks.innerHTML =
            '<a href="/servicios/?pieza=' + escape(key) + '" data-back-to-hub="' + escape(key) + '">← Elegir otra marca</a>' +
            secondLink;
        }
      }
      if (defaultTitle) {
        const pageLabel = state.brand && state.model
          ? hubTitle + ' ' + state.brand + ' ' + state.model
          : state.brand
            ? hubTitle + ' ' + state.brand
            : hubTitle;
        document.title = pageLabel + ' | MENIGAR';
      }
    };

    const showHub = key => {
      const hub = hubByKey.get(key);
      if (!hub) return false;
      pauseVideos(key);
      hubs.forEach(node => { node.hidden = node.dataset.hub !== key; });
      const showcase = document.getElementById('catalog-showcase');
      const catalogo = document.getElementById('catalogo');
      const area = document.getElementById('resultados');
      const helpBand = document.querySelector('.s-help');
      const compSelect = document.getElementById('catalog-component');
      if (showcase) showcase.hidden = true;
      if (brandStep) brandStep.hidden = true;
      if (modelStep) modelStep.hidden = true;
      if (catalogo) {
        catalogo.hidden = true;
        catalogo.classList?.toggle('is-filtering', false);
        catalogo.classList?.toggle('is-specialty-locked', false);
        catalogo.classList?.toggle('is-guided-results', false);
      }
      if (area) area.hidden = true;
      if (helpBand) helpBand.hidden = false;
      if (compSelect) compSelect.value = key;
      const hubState = { q: '', brand: '', model: '', component: key, page: 1 };
      syncIntro(hubState);
      document.querySelectorAll('[data-context-consult]').forEach(link => { link.href = consultUrl(hubState); });
      return true;
    };

    const hideAll = () => {
      pauseVideos('');
      hubs.forEach(node => { node.hidden = true; });
      if (brandStep) brandStep.hidden = true;
      if (modelStep) modelStep.hidden = true;
      const catalogo = document.getElementById('catalogo');
      if (catalogo) catalogo.hidden = false;
    };

    const showBrandStep = (state, brandFamilies) => {
      if (!brandStep || !state.brand) return false;
      pauseVideos('');
      hubs.forEach(node => { node.hidden = true; });
      const showcase = document.getElementById('catalog-showcase');
      const catalogo = document.getElementById('catalogo');
      const area = document.getElementById('resultados');
      const helpBand = document.querySelector('.s-help');
      if (showcase) showcase.hidden = true;
      if (modelStep) modelStep.hidden = true;
      if (catalogo) {
        catalogo.hidden = true;
        catalogo.classList?.toggle('is-filtering', false);
        catalogo.classList?.toggle('is-specialty-locked', false);
        catalogo.classList?.toggle('is-guided-results', false);
      }
      if (area) area.hidden = true;
      if (helpBand) helpBand.hidden = false;

      const mainFams = brandFamilies.filter(fam => fam.isMain);
      const minorFams = brandFamilies.filter(fam => !fam.isMain);
      const baseConsult = consultUrl({ brand: state.brand });

      if (!brandFamilies.length) {
        brandStep.innerHTML =
          '<div class="container"><div class="empty-results">' +
            '<span class="empty-icon">' + icon('ecu') + '</span>' +
            '<h3>No tenemos fichas publicadas para ' + escape(state.brand) + '.</h3>' +
            '<p>Que no aparezca en el catálogo no significa que no podamos repararla. Envíanos una foto y dinos qué ocurre.</p>' +
            '<a class="button button-primary" href="' + escape(baseConsult) + '">Consultar mi pieza ↗</a><br>' +
            '<a class="text-link" href="/servicios/" data-show-showcase>← Ver todas las marcas</a>' +
          '</div></div>';
      } else {
        const cardsHtml = mainFams.map(fam => {
          const meta = specialtyMeta.get(fam.key) || { mediaHtml: '', text: '' };
          const mediaHtml = meta.mediaHtml || ('<span class="empty-icon">' + icon(fam.key) + '</span>');
          const metaLabel = fam.directHref
            ? 'Acceso directo a la ficha'
            : fam.modelCount >= 2
              ? (fam.modelCount + ' modelos')
              : (fam.fichaCount === 1 ? '1 servicio' : fam.fichaCount + ' opciones');
          const href = fam.directHref || ('/servicios/?' + newSearchParams({ brand: state.brand, component: fam.key }).toString());
          const actionAttr = fam.directHref ? ' data-brand-step-direct="1"' : ' data-brand-step-pick="' + escape(fam.key) + '"';
          return (
            '<li><a class="s-family" href="' + escape(href) + '"' + actionAttr + '>' +
              '<span class="s-family-media">' + mediaHtml + '</span>' +
              '<span class="s-family-body">' +
                '<span class="s-family-name">' + escape(fam.name) + '</span>' +
                (meta.text ? '<span class="s-family-text">' + escape(meta.text) + '</span>' : '') +
                '<span class="s-family-meta">' + escape(metaLabel) + '</span>' +
              '</span>' +
              '<span class="s-family-go" aria-hidden="true">→</span>' +
            '</a></li>'
          );
        }).join('');
        const minorHtml = minorFams.length
          ? '<div class="s-minor s-brand-minor"><p>Otras piezas para ' + escape(state.brand) + '</p><ul>' +
              minorFams.map(fam => {
                const href = fam.directHref || ('/servicios/?' + newSearchParams({ brand: state.brand, component: fam.key }).toString());
                const actionAttr = fam.directHref ? ' data-brand-step-direct="1"' : ' data-brand-step-pick="' + escape(fam.key) + '"';
                return '<li><a href="' + escape(href) + '"' + actionAttr + '>' + escape(fam.name) + ' <span aria-hidden="true">→</span></a></li>';
              }).join('') +
            '</ul></div>'
          : '';
        brandStep.innerHTML =
          '<div class="container">' +
            '<div class="s-head">' +
              '<p class="eyebrow">Paso 2 · Tu pieza</p>' +
              '<h2 id="brand-step-title">¿Qué pieza falla en tu ' + escape(state.brand) + '?</h2>' +
              '<p>Solo mostramos las especialidades disponibles para ' + escape(state.brand) + '.</p>' +
            '</div>' +
            (cardsHtml ? '<ul class="s-families s-brand-families">' + cardsHtml + '</ul>' : '') +
            minorHtml +
          '</div>';
      }
      brandStep.hidden = false;
      syncIntro(state, { inBrandStep: true, familyCount: brandFamilies.length });
      document.querySelectorAll('[data-context-consult]').forEach(link => { link.href = baseConsult; });
      return true;
    };

    const showModelStep = (state, models, opts = {}) => {
      const hub = hubByKey.get(state.component);
      if (!hub || !modelStep) return false;
      pauseVideos('');
      hubs.forEach(node => { node.hidden = true; });
      const showcase = document.getElementById('catalog-showcase');
      const catalogo = document.getElementById('catalogo');
      const area = document.getElementById('resultados');
      const helpBand = document.querySelector('.s-help');
      if (showcase) showcase.hidden = true;
      if (brandStep) brandStep.hidden = true;
      if (catalogo) {
        catalogo.hidden = true;
        catalogo.classList?.toggle('is-filtering', false);
        catalogo.classList?.toggle('is-specialty-locked', false);
        catalogo.classList?.toggle('is-guided-results', false);
      }
      if (area) area.hidden = true;
      if (helpBand) helpBand.hidden = false;

      const hubTitle = hub.dataset.hubTitle || '';
      const hubProse = proseTitle(hubTitle);
      const baseConsult = consultUrl({ brand: state.brand, component: state.component });
      const filterHtml = models.length > 6
        ? '<div class="s-model-tools">' +
            '<label class="p-visually-hidden" for="model-step-filter">Filtrar modelo de ' + escape(state.brand) + '</label>' +
            '<svg class="s-model-filter-icon" viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></svg>' +
            '<input type="search" id="model-step-filter" class="s-model-filter" data-model-step-filter placeholder="Filtrar modelo de ' + escape(state.brand) + '…" autocomplete="off">' +
          '</div>'
        : '';
      const cardsHtml = models.map(name =>
        '<li data-model-item data-model-search="' + escape(normalize(name)) + '">' +
          '<button type="button" class="s-model-card" data-model-step-pick="' + escape(name) + '">' +
            '<span class="s-model-card-name">' + escape(name) + '</span>' +
            '<span class="s-model-card-go" aria-hidden="true">→</span>' +
          '</button>' +
        '</li>'
      ).join('');
      const stepLabel = opts.entryFlow === 'brand' ? 'Paso 3 · Elige tu modelo' : 'Paso 2 · Elige tu modelo';
      modelStep.innerHTML =
        '<div class="container">' +
          '<div class="s-models-head">' +
            '<div class="s-head">' +
              '<p class="eyebrow">' + stepLabel + '</p>' +
              '<h2 id="model-step-title">¿Qué modelo de ' + escape(state.brand) + ' tienes?</h2>' +
              '<p>' + models.length + ' modelos en ' + escape(hubProse) + '. Solo te mostraremos los servicios de ese modelo.</p>' +
            '</div>' +
            filterHtml +
          '</div>' +
          '<ul class="s-models-grid">' + cardsHtml + '</ul>' +
          '<p class="s-models-empty" data-model-step-empty hidden>No encontramos ese modelo de ' + escape(state.brand) + ' en ' + escape(hubProse) + '. ' +
            '<a href="' + escape(baseConsult) + '" data-model-empty-consult>Consúltanos con una foto →</a></p>' +
        '</div>';
      modelStep.hidden = false;

      const filterInput = modelStep.querySelector('[data-model-step-filter]');
      if (filterInput) {
        filterInput.addEventListener('input', () => {
          const raw = filterInput.value.trim();
          const term = normalize(raw);
          const items = [...modelStep.querySelectorAll('[data-model-item]')];
          let visible = 0;
          items.forEach(item => {
            const match = !term || (item.dataset.modelSearch || '').includes(term);
            item.hidden = !match;
            if (match) visible += 1;
          });
          const emptyEl = modelStep.querySelector('[data-model-step-empty]');
          if (emptyEl) emptyEl.hidden = visible > 0;
          const emptyLink = modelStep.querySelector('[data-model-empty-consult]');
          if (emptyLink) emptyLink.href = consultUrl({ brand: state.brand, model: raw, component: state.component });
        });
      }

      syncIntro(state, { inModelStep: true, hasModelsStep: true, entryFlow: opts.entryFlow });
      document.querySelectorAll('[data-context-consult]').forEach(link => { link.href = consultUrl(state); });
      return true;
    };

    const applyBrandFilter = (hub, term) => {
      const items = [...hub.querySelectorAll('[data-brand-item]')];
      const expandBtn = hub.querySelector('[data-hub-expand]');
      const moreWrap = expandBtn ? expandBtn.parentElement : null;
      const emptyNote = hub.querySelector('[data-hub-empty]');
      const expanded = expandBtn?.getAttribute('aria-expanded') === 'true';
      const activeTab = hub.querySelector('[data-hub-segment][aria-selected="true"]');
      const activeSegment = activeTab ? activeTab.dataset.hubSegment : '';
      let visible = 0;
      let segmentHasExtra = false;
      items.forEach(item => {
        if (term) {
          const match = (item.dataset.brandSearch || '').includes(term);
          item.hidden = !match;
          if (match) visible += 1;
        } else {
          const itemSegment = item.dataset.brandVehicle || '';
          if (activeSegment && itemSegment && itemSegment !== activeSegment) {
            item.hidden = true;
            return;
          }
          const isExtra = item.classList ? item.classList.contains('s-brand-extra') : false;
          if (isExtra) segmentHasExtra = true;
          item.hidden = isExtra && !expanded;
          if (!item.hidden) visible += 1;
        }
      });
      if (moreWrap) moreWrap.hidden = Boolean(term) || !segmentHasExtra;
      if (emptyNote) emptyNote.hidden = visible > 0;
    };

    const applyHubSegment = (hub, segment) => {
      const marquees = [...hub.querySelectorAll('[data-hub-marquee]')];
      if (marquees.length) {
        marquees.forEach(m => { m.hidden = Boolean(segment && m.dataset.hubMarquee !== segment); });
      }
      const brandSelect = hub.querySelector('[data-hub-brand-select]');
      if (brandSelect && segment) {
        let count = 0;
        [...brandSelect.options].forEach((opt, idx) => {
          if (idx === 0) return;
          const seg = opt.dataset?.brandVehicle || '';
          const visible = !seg || seg === segment;
          opt.hidden = !visible;
          opt.disabled = !visible;
          if (visible) count += 1;
        });
        if (brandSelect.options[0]) brandSelect.options[0].textContent = 'Selecciona tu marca (' + count + ')…';
        brandSelect.value = '';
      }
    };

    // Wire live brand filtering, optional vehicle segment tabs, brand select dropdowns, and expand button once.
    hubs.forEach(hub => {
      const filterInput = hub.querySelector('[data-hub-brand-filter]');
      if (filterInput) {
        filterInput.addEventListener('input', () => applyBrandFilter(hub, normalize(filterInput.value)));
      }
      const expandBtn = hub.querySelector('[data-hub-expand]');
      if (expandBtn) {
        expandBtn.addEventListener('click', () => {
          const nextExpanded = expandBtn.getAttribute('aria-expanded') !== 'true';
          expandBtn.setAttribute('aria-expanded', String(nextExpanded));
          const defaultLabel = expandBtn.dataset.expandLabel || ('Ver todas las marcas (' + (expandBtn.dataset.totalBrands || '') + ')');
          expandBtn.textContent = nextExpanded ? 'Mostrar menos marcas' : defaultLabel;
          applyBrandFilter(hub, '');
        });
      }
      const segmentTabs = [...hub.querySelectorAll('[data-hub-segment]')];
      if (segmentTabs.length) {
        const activeTab = segmentTabs.find(t => t.getAttribute('aria-selected') === 'true');
        if (activeTab) applyHubSegment(hub, activeTab.dataset.hubSegment);
        segmentTabs.forEach(tab => {
          tab.addEventListener('click', () => {
            segmentTabs.forEach(other => {
              const selected = other === tab;
              other.setAttribute('aria-selected', String(selected));
              other.classList?.toggle('is-active', selected);
            });
            if (filterInput && filterInput.value) filterInput.value = '';
            if (expandBtn) {
              expandBtn.setAttribute('aria-expanded', 'false');
              expandBtn.textContent = expandBtn.dataset.expandLabel || ('Ver todas las marcas (' + (expandBtn.dataset.totalBrands || '') + ')');
            }
            applyHubSegment(hub, tab.dataset.hubSegment);
            if (!hub.querySelector('[data-hub-marquee]')) applyBrandFilter(hub, '');
          });
        });
      }
      const directSelect = hub.querySelector('[data-hub-brand-select][data-hub-direct="1"]');
      if (directSelect) {
        directSelect.addEventListener('change', () => {
          const target = directSelect.value;
          if (isSafeDirectPath(target)) location.href = target;
        });
      }
    });

    return { has: key => hubByKey.has(key), get: key => hubByKey.get(key), hasBrandStep: Boolean(brandStep), hasModelStep: Boolean(modelStep), showHub, showBrandStep, showModelStep, hideAll, syncIntro };
  }

  // The services page opens with its specialties and featured services, which need no data. The
  // catalogue (3.45 MB) loads when the visitor arrives with a search, chooses a brand, uses the
  // search or the selector, or scrolls near it; whatever was chosen in the meantime is kept.
  function setupCatalogue() {
    const form = document.getElementById('catalog-filter-form');
    if (!form) {
      // Standalone specialty landing pages (e.g. /reparacion-abs/) still wire their hub brand tabs & filter.
      if (document.querySelectorAll('.s-hub[data-hub]').length) createHubController();
      return;
    }
    const hubCtrl = createHubController();
    const source = form.dataset?.catalogSrc;
    if (all.length || !source) { startCatalogue(form, hubCtrl); return; }
    const fields = ['catalog-query', 'catalog-brand', 'catalog-model', 'catalog-component'].map(id => document.getElementById(id)).filter(Boolean);
    let loading = null;
    let pending = null;
    let pendingScroll = false;
    const intended = () => {
      const params = new URLSearchParams();
      [['q', 'catalog-query'], ['marca', 'catalog-brand'], ['modelo', 'catalog-model'], ['pieza', 'catalog-component']].forEach(([key, id]) => {
        const value = (document.getElementById(id)?.value || '').trim();
        if (value) params.set(key, value);
      });
      return params;
    };
    const isHubOnly = params => {
      const key = (params.get('pieza') || '').trim();
      return Boolean(key && hubCtrl.has(key) && !params.get('q') && !params.get('marca') && !params.get('modelo') && !params.get('pagina'));
    };
    const load = () => loading ||= new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = source;
      script.onload = resolve;
      script.onerror = reject;
      document.head.appendChild(script);
    }).then(() => {
      useCatalogue();
      if (pending) history.replaceState(null, '', location.pathname + (pending.toString() ? '?' + pending : '') + (pendingScroll ? '#resultados' : ''));
      // Typing fires no change event, so words typed while the catalogue arrives are not in
      // `pending`, and startCatalogue fills the box from the address. Keep what the visitor wrote.
      const query = document.getElementById('catalog-query');
      const typed = query ? query.value : '';
      startCatalogue(form, hubCtrl);
      if (query && typed && query.value !== typed) query.value = typed;
    }).catch(() => {
      hubCtrl.hideAll();
      const count = document.getElementById('results-count');
      const area = document.getElementById('resultados');
      if (area) area.hidden = false;
      if (count) count.textContent = 'No se ha podido cargar el catálogo. Vuelve a intentarlo o consúltanos directamente.';
    });
    // While the catalogue arrives, the visitor already sees where the results will be.
    const showLoading = (scroll = true) => {
      hubCtrl.hideAll();
      const area = document.getElementById('resultados');
      const showcase = document.getElementById('catalog-showcase');
      if (!area) return;
      document.getElementById('catalogo')?.classList?.toggle('is-filtering', true);
      area.hidden = false;
      if (showcase) showcase.hidden = true;
      document.getElementById('results-count').textContent = 'Cargando catálogo…';
      if (scroll) area.scrollIntoView({block:'start', behavior:'instant'});
    };
    const showShowcasePreload = () => {
      hubCtrl.hideAll();
      const showcase = document.getElementById('catalog-showcase');
      const area = document.getElementById('resultados');
      const compSelect = document.getElementById('catalog-component');
      if (showcase) showcase.hidden = false;
      if (area) area.hidden = true;
      if (compSelect) compSelect.value = '';
      document.getElementById('catalogo')?.classList?.toggle('is-filtering', false);
      document.getElementById('catalogo')?.classList?.toggle('is-specialty-locked', false);
      hubCtrl.syncIntro({});
    };
    const isGuidedStepParams = params => Boolean(
      (params.get('marca') || '').trim() && !params.get('q') && !params.get('modelo') && !params.get('pagina')
    );
    const params = new URLSearchParams(location.search);
    if (isHubOnly(params)) {
      hubCtrl.showHub(params.get('pieza'));
      window.scrollTo?.({ top: 0, behavior: 'instant' });
    } else if (['q', 'marca', 'modelo', 'pieza', 'pagina'].some(key => params.get(key))) {
      showLoading(!isGuidedStepParams(params));
      load();
      return;
    }
    // Pre-catalogue clicks & hub dropdown selects: specialty hubs open in 0 ms; 1-ficha links navigate directly;
    // brand logos/selects trigger loading cleanly at the top (no jump to #resultados).
    document.addEventListener('change', event => {
      if (all.length) return;
      const hubSelect = event.target?.closest?.('[data-hub-brand-select]');
      if (!hubSelect || hubSelect.dataset.hubDirect === '1' || !hubSelect.value) return;
      const comp = hubSelect.dataset.hubBrandSelect;
      const picked = hubSelect.value;
      hubSelect.value = '';
      if (isSafeDirectPath(picked)) {
        location.href = picked;
        return;
      }
      const qInput = document.getElementById('catalog-query');
      if (qInput) qInput.value = '';
      const nextParams = new URLSearchParams();
      if (comp) nextParams.set('pieza', comp);
      nextParams.set('marca', picked);
      history.pushState(null, '', location.pathname + '?' + nextParams.toString());
      pending = null;
      pendingScroll = false;
      showLoading(false);
      window.scrollTo?.({ top: 0, behavior: 'instant' });
      load();
    });
    document.addEventListener('click', event => {
      if (all.length) return;
      const carouselBrand = event.target.closest('a[data-carousel-brand]');
      if (carouselBrand && !event.metaKey && !event.ctrlKey && !event.shiftKey) {
        event.preventDefault();
        const qInput = document.getElementById('catalog-query');
        if (qInput) qInput.value = '';
        const nextParams = new URLSearchParams();
        nextParams.set('marca', carouselBrand.dataset.carouselBrand);
        history.pushState(null, '', location.pathname + '?' + nextParams.toString());
        pending = null;
        pendingScroll = false;
        showLoading(false);
        window.scrollTo?.({ top: 0, behavior: 'instant' });
        load();
        return;
      }
      const hubBrand = event.target.closest('a[data-hub-brand]');
      if (hubBrand && !event.metaKey && !event.ctrlKey && !event.shiftKey) {
        event.preventDefault();
        const qInput = document.getElementById('catalog-query');
        if (qInput) qInput.value = '';
        const nextParams = new URLSearchParams();
        if (hubBrand.dataset.hubComponent) nextParams.set('pieza', hubBrand.dataset.hubComponent);
        if (hubBrand.dataset.hubBrand) nextParams.set('marca', hubBrand.dataset.hubBrand);
        history.pushState(null, '', location.pathname + '?' + nextParams.toString());
        pending = null;
        pendingScroll = false;
        showLoading(false);
        window.scrollTo?.({ top: 0, behavior: 'instant' });
        load();
        return;
      }
      const back = event.target.closest('[data-show-showcase]');
      if (back && !event.metaKey && !event.ctrlKey && !event.shiftKey) {
        event.preventDefault();
        history.pushState(null, '', '/servicios/');
        pending = null;
        showShowcasePreload();
        window.scrollTo?.({ top: 0, behavior: 'instant' });
        return;
      }
      const backHub = event.target.closest('[data-back-to-hub]');
      if (backHub && !event.metaKey && !event.ctrlKey && !event.shiftKey) {
        const key = backHub.dataset.backToHub;
        if (hubCtrl.has(key)) {
          event.preventDefault();
          history.pushState(null, '', '/servicios/?pieza=' + encodeURIComponent(key));
          pending = null;
          hubCtrl.showHub(key);
          window.scrollTo?.({ top: 0, behavior: 'instant' });
          return;
        }
      }
      const link = event.target.closest('a[data-catalog-link]');
      if (!link || event.metaKey || event.ctrlKey || event.shiftKey) return;
      event.preventDefault();
      const linked = new URLSearchParams(link.search);
      if (isHubOnly(linked)) {
        const key = linked.get('pieza');
        history.pushState(null, '', link.pathname + '?pieza=' + encodeURIComponent(key));
        pending = null;
        hubCtrl.showHub(key);
        window.scrollTo?.({ top: 0, behavior: 'instant' });
        return;
      }
      history.pushState(null, '', link.pathname + link.search + '#resultados');
      pending = null;
      showLoading();
      load();
    });
    window.addEventListener('popstate', () => {
      if (all.length) return;
      const nextParams = new URLSearchParams(location.search);
      if (isHubOnly(nextParams)) hubCtrl.showHub(nextParams.get('pieza'));
      else if (['q', 'marca', 'modelo', 'pieza', 'pagina'].some(key => nextParams.get(key))) { showLoading(); load(); }
      else showShowcasePreload();
    });
    const act = event => {
      if (all.length) return;
      if (event.type === 'submit') event.preventDefault();
      if (event.type !== 'focusin' && event.type !== 'pointerdown') {
        pending = intended();
        pendingScroll = !isGuidedStepParams(pending);
      }
      const area = document.getElementById('resultados');
      if (pending?.toString() && area) {
        showLoading(pendingScroll);
        if (!pendingScroll) window.scrollTo?.({ top: 0, behavior: 'instant' });
      }
      load();
    };
    form.addEventListener('submit', act);
    fields.forEach(field => ['focusin', 'pointerdown', 'change'].forEach(type => field.addEventListener(type, act)));
    // Warm up the catalogue quietly on first pointer touch of a brand card so the click is instant.
    document.querySelectorAll('[data-hub-brand], [data-carousel-brand]').forEach(card => card.addEventListener('pointerdown', () => { if (!all.length) load(); }, { once: true }));
    if (/^#(catalogo|paso-a-paso|resultados)$/.test(location.hash) && !isHubOnly(params)) load();
    else if (!isHubOnly(params) && 'IntersectionObserver' in window) {
      const near = new IntersectionObserver(entries => { if (entries.some(entry => entry.isIntersecting)) { near.disconnect(); load(); } }, { rootMargin: '600px 0px' });
      near.observe(document.getElementById('catalogo') || form);
    }
  }

  function startCatalogue(form, hubCtrl = createHubController()) {
    const query = document.getElementById('catalog-query');
    const advanced = document.getElementById('catalog-advanced');
    const brand = document.getElementById('catalog-brand');
    const model = document.getElementById('catalog-model');
    const component = document.getElementById('catalog-component');
    const resultList = document.getElementById('catalog-results');
    const relatedBrand = document.getElementById('catalog-related-brand');
    const resultCount = document.getElementById('results-count');
    const pagination = document.getElementById('results-pagination');
    const activeFilters = document.getElementById('active-filters');
    const resultGuidance = document.getElementById('results-guidance');
    const filterPanel = document.getElementById('catalog-filter-panel');
    const selection = document.getElementById('catalog-selection');
    const selectionText = document.getElementById('catalog-selection-text');
    const editSelection = document.querySelector('[data-catalog-edit]');
    const showcase = document.getElementById('catalog-showcase');
    const familyBrands = document.getElementById('family-brands');
    const brandModelsEl = document.getElementById('brand-models');
    const resultsBack = document.getElementById('results-back');
    const pageSize = 18;
    let state;
    let entryFlow = 'piece';
    let filtersExpanded = false;
    const mobileFilters = () => matchMedia('(max-width: 760px)').matches;
    const isSpecialtyLocked = () => Boolean(state.component && hubCtrl.has(state.component));
    const brandFamiliesFor = brandName => {
      const brandRecords = all.filter(record => normalize(record.brand) === normalize(brandName));
      const mainOrder = ['cuadro', 'abs', 'multimedia', 'display', 'cambio', 'palanca'];
      const orderRank = key => {
        const idx = mainOrder.indexOf(key);
        return idx >= 0 ? idx : mainOrder.length + 1;
      };
      const byKey = new Map();
      brandRecords.forEach(record => {
        const key = record.componentKey;
        if (!key) return;
        if (!byKey.has(key)) byKey.set(key, []);
        byKey.get(key).push(record);
      });
      return [...byKey.entries()]
        .map(([key, recs]) => {
          const fam = familyByKey.get(key);
          const scopedModels = modelsFor(brandName, key);
          const directHref = recs.length === 1 && scopedModels.length < 2
            ? safeLocal(recs[0].localPath) + '?' + new URLSearchParams({ marca: brandName, familia: key }).toString()
            : '';
          return {
            key,
            name: fam ? fam.name : (recs[0].componentName || key),
            isMain: hubCtrl.has(key),
            modelCount: scopedModels.length,
            fichaCount: recs.length,
            directHref
          };
        })
        .sort((a, b) => orderRank(a.key) - orderRank(b.key) || collator.compare(a.name, b.name));
    };
    const renderFilterSummary = () => {
      if (!filterPanel || !selection || !selectionText || !editSelection) return;
      // The summary already sits under the label «Tu búsqueda», so the typed words go in as they are.
      const values = [state.brand, state.model, familyByKey.get(state.component)?.name, state.q].filter(Boolean);
      const collapsed = mobileFilters() && values.length > 0 && !filtersExpanded;
      selectionText.textContent = values.join(' · ');
      selection.hidden = !collapsed;
      filterPanel.hidden = collapsed;
      editSelection.setAttribute('aria-expanded', String(!collapsed));
    };
    const parseLocation = () => {
      const params = new URLSearchParams(location.search);
      const givenBrand = (params.get('marca') || '').slice(0, 120).trim();
      const givenModel = (params.get('modelo') || '').slice(0, 120).trim();
      const next = { q: (params.get('q') || '').slice(0, 180).trim(), brand: findBrand(givenBrand) || givenBrand, model: givenModel, component: validFamily(params.get('pieza')), page: Math.max(1, parseInt(params.get('pagina'), 10) || 1) };
      // Keep an unknown vehicle in the URL and consultation; do not broaden it silently.
      const knownModels = modelsFor(next.brand, next.component);
      const allBrandModels = next.component ? modelsFor(next.brand) : knownModels;
      next.model = knownModels.find(value => normalize(value) === normalize(givenModel)) || allBrandModels.find(value => normalize(value) === normalize(givenModel)) || givenModel;
      return next;
    };
    const selectedOptions = (entries, value) => value && !entries.some(entry => normalize(entry) === normalize(value)) ? [...entries, value] : entries;
    const populate = () => {
      query.value = state.q;
      if (advanced && state.q) advanced.open = true;
      const availableBrands = isSpecialtyLocked() ? brandsForComponent(state.component) : brands;
      const browsingLanding = !state.q && !state.brand && !state.model && !state.component;
      const brandLabel = browsingLanding ? 'Selecciona tu marca (' + availableBrands.length + ')…' : 'Todas las marcas';
      options(brand, selectedOptions(availableBrands, state.brand), brandLabel, state.brand);
      const scopedModels = modelsFor(state.brand, state.component);
      options(model, selectedOptions(scopedModels, state.model), 'Todos los modelos', state.model);
      const componentEntries = familiesForBrand(state.brand);
      if (state.component && !componentEntries.some(entry => entry.value === state.component)) componentEntries.push({value:state.component, label:familyByKey.get(state.component).name + ' · consultar'});
      options(component, componentEntries, 'Todas las piezas', state.component);
    };
    const updateUrl = (replace = false) => {
      const params = newSearchParams(state).toString();
      history[replace ? 'replaceState' : 'pushState'](null, '', location.pathname + (params ? '?' + params : ''));
    };
    const resultHtml = (item, isGeneric = false) => {
      const record = item.record;
      const family = record.componentName || familyByKey.get(record.componentKey)?.name || 'Reparación electrónica';
      const publicTitle = record.publicTitle || record.title;
      const group = modelGroupFor(record, state.model);
      const selectedModel = ['documented', 'model-family'].includes(item.vehicleMatch) ? state.model : record.model;
      const familyGroups = item.vehicleMatch === 'model-family' ? familyGroupsFor(record, state.model) : [];
      const vehicle = [record.brand, selectedModel].filter(Boolean).join(' · ');
      const detailUrl = safeLocal(record.localPath) + (familyGroups.length ? '?' + new URLSearchParams({marca:record.brand, modelo:state.model}).toString() : '') + modelAnchor(group);
      // 9 Dec 2026, the user: the card only names the piece and opens its ficha. Faults, references, models and
      // the consultation already live in the ficha, so repeating them here only adds exits and noise.
      // A note stays only when it explains why the card is listed: what the search matched, or a general ficha.
      const context = new URLSearchParams();
      if (state.brand) context.set('marca', state.brand);
      if (state.model) context.set('modelo', state.model);
      if (state.component) context.set('familia', state.component);
      copyQueryContext(context, state, record.uid, item);
      // A plain word match («Servicio relacionado») says nothing the title does not; only a matched reference or
      // fault code, or a general ficha, earns a note.
      const matchText = isGeneric ? 'Consulta si sirve para tu modelo' : item.matchValue ? item.match : '';
      const match = matchText ? '<div class="result-match"><strong>' + escape(matchText) + '</strong>' + (item.matchValue ? '<br>' + escape(item.matchValue) : '') + '</div>' : '';
      const groupImages = group ? (group.blocks || []).flatMap(block => block.images || []) : state.model && modelGroupsFor(record).length ? [] : (record.gallery || []);
      const photo = groupImages.find(image => /^\/assets\/[a-z0-9_./-]+$/i.test(image.src || ''));
      const imageHtml = photo ? '<div class="result-image"><img src="' + escape(photo.src) + '" alt="' + escape(photo.alt || 'Fotografía publicada en esta ficha de reparación') + '" width="640" height="480" loading="lazy" decoding="async"></div>' : '';
      const familyVariants = familyGroups.length ? '<div class="result-variants">' + familyGroups.map(variant => {
        const variantUrl = safeLocal(record.localPath) + '?' + new URLSearchParams({marca:record.brand, modelo:variant.model}).toString() + modelAnchor(variant);
        const image = (variant.blocks || []).flatMap(block => block.images || []).find(value => /^\/assets\/[a-z0-9_./-]+$/i.test(value.src || ''));
        const variantImage = image ? '<div class="result-variant-media"><img src="' + escape(image.src) + '" alt="' + escape(image.alt || ('Pieza publicada para ' + record.brand + ' ' + variant.model)) + '" width="640" height="480" loading="lazy" decoding="async"></div>' : '';
        return '<section class="result-variant">' + variantImage + '<div class="result-variant-body"><h4><a href="' + escape(withContext(variantUrl, context)) + '">' + escape(record.brand + ' ' + variant.model) + '</a></h4></div></section>';
      }).join('') + '</div>' : '';
      return '<article class="result-card' + (familyGroups.length ? ' result-card--variants' : ' result-card--link') + (isGeneric ? ' result-card--generic' : '') + '" data-uid="' + escape(record.uid) + '">' + imageHtml + '<div class="result-meta">' + (vehicle ? '<span class="result-vehicle">' + escape(vehicle) + '</span>' : '') + '<span class="result-family">' + escape(family) + '</span></div><h3><a href="' + escape(withContext(detailUrl, context)) + '">' + escape(publicTitle) + '</a></h3>' + match + familyVariants + '</article>';
    };
    const render = () => {
      const browsing = !state.q && !state.brand && !state.model && !state.component;
      const locked = isSpecialtyLocked();
      const inHub = Boolean(locked && !state.brand && !state.model && !state.q);
      const inBrandStep = Boolean(state.brand && !state.component && !state.model && !state.q && hubCtrl.hasBrandStep);
      const scopedBrandModels = locked && state.brand ? modelsFor(state.brand, state.component) : [];
      const hasModelsStep = Boolean(locked && state.brand && scopedBrandModels.length >= 2 && hubCtrl.hasModelStep);
      const inModelStep = Boolean(hasModelsStep && !state.model && !state.q);
      const guidedResults = Boolean(((locked && !inHub) || (hubCtrl.hasBrandStep && state.brand && state.component)) && !state.q && !inModelStep && !inBrandStep);
      const helpBand = document.querySelector('.s-help');
      const catalogo = document.getElementById('catalogo');

      // Mode 1: Specialty Hub (video + recurring services + brand logo grid, zero catalog dump).
      if (inHub) {
        hubCtrl.showHub(state.component);
        pagination.innerHTML = '';
        if (familyBrands) familyBrands.hidden = true;
        if (brandModelsEl) brandModelsEl.hidden = true;
        return;
      }

      // Mode 1.5: Brand Child Step (Brand selected -> ONLY choose which piece fails; zero catalog dump).
      if (inBrandStep) {
        entryFlow = 'brand';
        hubCtrl.showBrandStep(state, brandFamiliesFor(state.brand));
        pagination.innerHTML = '';
        if (familyBrands) familyBrands.hidden = true;
        if (brandModelsEl) brandModelsEl.hidden = true;
        return;
      }

      // Mode 2: Model Step (Specialty + Brand -> ONLY choose the car model; ZERO service cards shown yet).
      if (inModelStep) {
        hubCtrl.showModelStep(state, scopedBrandModels, { entryFlow });
        pagination.innerHTML = '';
        if (familyBrands) familyBrands.hidden = true;
        if (brandModelsEl) brandModelsEl.hidden = true;
        return;
      }

      hubCtrl.hideAll();
      hubCtrl.syncIntro(state, { inModelStep: false, hasModelsStep, entryFlow });
      catalogo?.classList?.toggle('is-filtering', !browsing);
      catalogo?.classList?.toggle('is-specialty-locked', !browsing && locked);
      catalogo?.classList?.toggle('is-guided-results', !browsing && guidedResults);

      // Mode 3: General /servicios/ landing (single Brand selector + logo carousel + 6 specialties).
      if (showcase) {
        showcase.hidden = !browsing;
        document.getElementById('resultados').hidden = browsing;
        if (browsing) {
          if (helpBand) helpBand.hidden = false;
          renderFilterSummary();
          document.querySelectorAll('[data-context-consult]').forEach(link => { link.href = consultUrl(state); });
          pagination.innerHTML = '';
          if (familyBrands) familyBrands.hidden = true;
          if (brandModelsEl) brandModelsEl.hidden = true;
          return;
        }
      }

      // Mode 4: Filtered results (Level 3 exact Piece+Brand+Model, 0/1-model brand, or keyword/general search).
      if (resultsBack) {
        if (locked && state.model && hasModelsStep && !state.q) {
          resultsBack.textContent = '← Elegir otro modelo';
          resultsBack.href = '/servicios/?' + newSearchParams({ component: state.component, brand: state.brand }).toString();
          resultsBack.removeAttribute('data-show-showcase');
          resultsBack.removeAttribute('data-back-to-hub');
          resultsBack.removeAttribute('data-back-to-brand-step');
          resultsBack.setAttribute('data-back-to-brand', state.brand);
        } else if (state.brand && state.component && !state.q && (entryFlow === 'brand' || !locked)) {
          resultsBack.textContent = '← Cambiar pieza de ' + state.brand;
          resultsBack.href = '/servicios/?' + newSearchParams({ brand: state.brand }).toString();
          resultsBack.removeAttribute('data-show-showcase');
          resultsBack.removeAttribute('data-back-to-hub');
          resultsBack.removeAttribute('data-back-to-brand');
          resultsBack.setAttribute('data-back-to-brand-step', state.brand);
        } else if (locked) {
          resultsBack.textContent = '← Elegir otra marca';
          resultsBack.href = '/servicios/?pieza=' + encodeURIComponent(state.component);
          resultsBack.removeAttribute('data-show-showcase');
          resultsBack.removeAttribute('data-back-to-brand');
          resultsBack.removeAttribute('data-back-to-brand-step');
          resultsBack.setAttribute('data-back-to-hub', state.component);
        } else {
          resultsBack.textContent = 'Ver marcas y especialidades';
          resultsBack.href = '/servicios/';
          resultsBack.removeAttribute('data-back-to-hub');
          resultsBack.removeAttribute('data-back-to-brand');
          resultsBack.removeAttribute('data-back-to-brand-step');
          resultsBack.setAttribute('data-show-showcase', '');
        }
      }

      const items = window.MENIGAR_SEARCH.search(state.q, state);
      const generic = window.MENIGAR_SEARCH.brandOptions(state.q, state);
      const genericOnly = !items.length && generic.length > 0;
      const visibleItems = genericOnly ? generic : items;
      if (helpBand) helpBand.hidden = visibleItems.length === 0;
      const totalPages = Math.max(1, Math.ceil(visibleItems.length / pageSize));
      const requestedPage = state.page;
      state.page = Math.min(state.page, totalPages);
      if (state.page !== requestedPage) updateUrl(true);
      const start = (state.page - 1) * pageSize;
      const rangeSuffix = guidedResults && totalPages === 1 ? '' : ' · Mostrando ' + (start + 1) + '–' + Math.min(start + pageSize, visibleItems.length);
      resultCount.textContent = visibleItems.length ? visibleItems.length.toLocaleString('es-ES') + (genericOnly ? (visibleItems.length === 1 ? ' servicio para consultar' : ' servicios para consultar') : (visibleItems.length === 1 ? ' opción' : ' opciones')) + rangeSuffix : state.q ? 'No encontramos coincidencias con tu búsqueda y los filtros elegidos.' : 'No tenemos una ficha para esta combinación de vehículo y pieza.';
      const title = document.getElementById('results-title');
      title.textContent = genericOnly ? 'Servicios de ' + state.brand + ' para consultar' : state.q ? 'Resultados de tu búsqueda' : guidedResults ? 'Servicios disponibles' : [familyByKey.get(state.component)?.name, state.brand, state.model].filter(Boolean).join(' · ') || 'Piezas que reparamos';
      if (resultGuidance) {
        const guidanceText = items.some(item => item.vehicleMatch === 'model-family')
          ? 'Tenemos información para estas versiones del ' + [state.brand, state.model].filter(Boolean).join(' ') + '. Revisa cada versión o envíanos una foto si no sabes cuál es.'
          : genericOnly
            ? 'No hay una ficha específica para ' + state.model + '. Revisa estas opciones de la marca o pregúntanos por tu pieza.'
            : !items.length
              ? 'Podemos ayudarte aunque tu pieza no aparezca aquí. Envíanos una foto.'
              : '';
        resultGuidance.textContent = guidanceText;
        resultGuidance.hidden = !guidanceText;
      }
      const chips = [['q', state.q ? 'Tu búsqueda: ' + state.q : ''], ['brand', state.brand], ['model', state.model], ['component', familyByKey.get(state.component)?.name]];
      activeFilters.innerHTML = guidedResults ? '' : chips.filter(([,value]) => value).map(([key, value]) => '<button class="filter-chip" type="button" data-remove-filter="' + key + '" aria-label="Quitar filtro ' + escape(value) + '">' + escape(value) + '<span aria-hidden="true">×</span></button>').join('');
      renderFilterSummary();
      document.querySelectorAll('[data-context-consult]').forEach(link => { link.href = consultUrl(state); });
      if (brandModelsEl) {
        brandModelsEl.hidden = true;
        brandModelsEl.innerHTML = '';
      }
      if (!visibleItems.length) {
        const malformed = state.q && !normalize(state.q);
        resultList.innerHTML = '<div class="empty-results"><span class="empty-icon">' + icon('ecu') + '</span><h3>' + (malformed ? 'Revisa el texto de tu búsqueda.' : '¿No ves tu pieza? Consúltanos.') + '</h3><p>' + (malformed ? 'Escribe un modelo, las letras y números de una referencia o describe brevemente qué ocurre.' : 'Que no aparezca en esta lista no significa que no podamos repararla. Envíanos una foto y dinos qué ocurre.') + '</p><a class="button button-primary" href="' + consultUrl(state) + '">Consultar mi pieza ↗</a><br>' + (state.q ? '<button class="text-button" type="button" data-remove-filter="q">Ver opciones sin este texto</button><br>' : '') + (state.model && state.brand ? '<a class="text-link" href="/servicios/?' + newSearchParams({...state, model:'', page:1}).toString() + '">Ver modelos de ' + escape(state.brand) + ' →</a><br>' : '') + (state.q && (state.brand || state.model || state.component) ? '<button class="text-button" type="button" data-search-without-filters>Buscar este texto sin filtros de vehículo ni pieza</button><br>' : '') + '<button class="text-button" type="button" data-reset-filters>Volver a ver todas las piezas</button></div>';
      } else resultList.innerHTML = visibleItems.slice(start, start + pageSize).map(item => resultHtml(item, genericOnly)).join('');
      if (familyBrands) {
        // Replaced by the visual logo hub for every main specialty; keep hidden to avoid redundant text walls.
        familyBrands.hidden = true;
        familyBrands.innerHTML = '';
      }
      if (relatedBrand) {
        // Inside the guided specialty flow, never clutter exact model results with unrelated brand-level pages.
        const showRelated = !guidedResults && items.length && generic.length;
        relatedBrand.hidden = !showRelated;
        relatedBrand.innerHTML = showRelated ? '<h3>Otros servicios de ' + escape(state.brand) + '</h3><p>Revisa otras opciones de la marca. Si tu variante no aparece, te ayudamos a identificarla.</p><div class="results-grid">' + generic.slice(0, 3).map(item => resultHtml(item, true)).join('') + '</div>' + (generic.length > 3 ? '<a class="text-link" href="/servicios/?' + newSearchParams({...state, model:'', page:1}).toString() + '">Ver todos los servicios de la marca →</a>' : '') : '';
      }
      const pageLink = (page, text, current = false, label = '') => '<a href="/servicios/?' + newSearchParams({ ...state, page }).toString() + '#resultados" data-result-page="' + page + '"' + (current ? ' aria-current="page"' : '') + (label ? ' aria-label="' + label + '"' : '') + '>' + text + '</a>';
      if (totalPages <= 1) { pagination.innerHTML = ''; return; }
      const pageNumbers = unique([1, state.page - 1, state.page, state.page + 1, totalPages].filter(page => page > 0 && page <= totalPages)).map(Number).sort((a,b) => a-b);
      let previous = 0;
      let html = state.page > 1 ? pageLink(state.page - 1, '←', false, 'Página anterior') : '';
      pageNumbers.forEach(page => { if (previous && page > previous + 1) html += '<span class="pagination-dots" aria-hidden="true">…</span>'; html += pageLink(page, page, page === state.page, 'Página ' + page); previous = page; });
      if (state.page < totalPages) html += pageLink(state.page + 1, '→', false, 'Página siguiente');
      pagination.innerHTML = html;
    };
    const commit = () => { state = { q: query.value.trim().slice(0, 180), brand: brand.value, model: model.value, component: component.value, page: 1 }; updateUrl(); render(); };
    form.addEventListener('submit', event => { event.preventDefault(); filtersExpanded = false; commit(); if (mobileFilters() && !document.getElementById('resultados')?.hidden) { resultCount.focus(); document.getElementById('resultados').scrollIntoView({block:'start', behavior:'instant'}); } });
    // Preserve the active specialty (e.g. ABS or Cuadros) when changing brand or model;
    // when choosing a brand from the main /servicios/ selector, open the clean Brand Child Step at the top.
    brand.addEventListener('change', () => {
      filtersExpanded = true;
      const keptComponent = component.value;
      model.value = '';
      const componentEntries = familiesForBrand(brand.value);
      const stillValid = keptComponent && (!brand.value || componentEntries.some(entry => entry.value === keptComponent));
      const nextComponent = stillValid ? keptComponent : '';
      options(component, componentEntries, 'Todas las piezas', nextComponent);
      options(model, modelsFor(brand.value, nextComponent), 'Todos los modelos');
      if (!query.value.trim() && !nextComponent && brand.value) entryFlow = 'brand';
      commit();
      if (!query.value.trim() && brand.value) window.scrollTo?.({ top: 0, behavior: 'instant' });
    });
    model.addEventListener('change', () => {
      filtersExpanded = true;
      commit();
    });
    component.addEventListener('change', () => {
      filtersExpanded = true;
      const nextComponent = component.value;
      const nextModels = modelsFor(brand.value, nextComponent);
      const keptModel = nextModels.some(value => normalize(value) === normalize(model.value)) ? model.value : '';
      options(model, nextModels, 'Todos los modelos', keptModel);
      commit();
    });
    editSelection?.addEventListener('click', () => { filtersExpanded = true; renderFilterSummary(); brand.focus(); });
    document.addEventListener('change', event => {
      const hubSelect = event.target?.closest?.('[data-hub-brand-select]');
      if (!hubSelect || hubSelect.dataset.hubDirect === '1' || !hubSelect.value) return;
      const pickedRaw = hubSelect.value;
      hubSelect.value = '';
      if (isSafeDirectPath(pickedRaw)) {
        location.href = pickedRaw;
        return;
      }
      const comp = validFamily(hubSelect.dataset.hubBrandSelect) || state.component;
      const picked = findBrand(pickedRaw) || pickedRaw;
      entryFlow = 'piece';
      filtersExpanded = false;
      state = { q: '', brand: picked, model: '', component: comp, page: 1 };
      populate(); updateUrl(); render();
      window.scrollTo?.({ top: 0, behavior: 'instant' });
    });
    document.addEventListener('click', event => {
      const carouselBrand = event.target.closest('a[data-carousel-brand]');
      if (carouselBrand && !event.metaKey && !event.ctrlKey && !event.shiftKey) {
        event.preventDefault();
        entryFlow = 'brand';
        filtersExpanded = false;
        const picked = findBrand(carouselBrand.dataset.carouselBrand) || carouselBrand.dataset.carouselBrand;
        state = { q: '', brand: picked, model: '', component: '', page: 1 };
        populate(); updateUrl(); render();
        window.scrollTo?.({ top: 0, behavior: 'instant' });
        return;
      }
      const brandStepPick = event.target.closest('[data-brand-step-pick]');
      if (brandStepPick && !event.metaKey && !event.ctrlKey && !event.shiftKey) {
        event.preventDefault();
        entryFlow = 'brand';
        filtersExpanded = false;
        const pickedComp = validFamily(brandStepPick.dataset.brandStepPick);
        state = { q: '', brand: state.brand, model: '', component: pickedComp, page: 1 };
        populate(); updateUrl(); render();
        window.scrollTo?.({ top: 0, behavior: 'instant' });
        return;
      }
      const backBrandStep = event.target.closest('[data-back-to-brand-step]');
      if (backBrandStep && !event.metaKey && !event.ctrlKey && !event.shiftKey) {
        event.preventDefault();
        entryFlow = 'brand';
        filtersExpanded = false;
        const picked = findBrand(backBrandStep.dataset.backToBrandStep) || backBrandStep.dataset.backToBrandStep || state.brand;
        state = { q: '', brand: picked, model: '', component: '', page: 1 };
        populate(); updateUrl(); render();
        window.scrollTo?.({ top: 0, behavior: 'instant' });
        return;
      }
      const widen = event.target.closest('[data-search-without-filters]');
      if (widen) { filtersExpanded = true; state = {...state, brand:'', model:'', component:'', page:1}; populate(); updateUrl(); render(); resultCount.focus(); return; }
      const reset = event.target.closest('[data-reset-filters]');
      if (reset) { filtersExpanded = true; state = {q:'', brand:'', model:'', component:'', page:1}; populate(); updateUrl(); render(); brand.focus(); return; }
      const chip = event.target.closest('[data-remove-filter]');
      if (chip) {
        const key = chip.dataset.removeFilter;
        state[key] = '';
        if (key === 'brand') state.model = '';
        state.page = 1;
        populate(); updateUrl(); render();
        if (!document.getElementById('resultados')?.hidden) resultCount.focus();
        return;
      }
      const hubBrand = event.target.closest('a[data-hub-brand]');
      if (hubBrand && !event.metaKey && !event.ctrlKey && !event.shiftKey) {
        event.preventDefault();
        entryFlow = 'piece';
        filtersExpanded = false;
        state = { q: '', brand: findBrand(hubBrand.dataset.hubBrand) || hubBrand.dataset.hubBrand, model: '', component: validFamily(hubBrand.dataset.hubComponent) || state.component, page: 1 };
        populate(); updateUrl(); render();
        window.scrollTo?.({ top: 0, behavior: 'instant' });
        return;
      }
      const backHub = event.target.closest('[data-back-to-hub]');
      if (backHub && !event.metaKey && !event.ctrlKey && !event.shiftKey) {
        const key = validFamily(backHub.dataset.backToHub);
        if (key && hubCtrl.has(key)) {
          event.preventDefault();
          entryFlow = 'piece';
          filtersExpanded = false;
          state = { q: '', brand: '', model: '', component: key, page: 1 };
          populate(); updateUrl(); render();
          window.scrollTo?.({ top: 0, behavior: 'instant' });
          return;
        }
      }
      const backBrand = event.target.closest('[data-back-to-brand]');
      if (backBrand && !event.metaKey && !event.ctrlKey && !event.shiftKey) {
        event.preventDefault();
        filtersExpanded = false;
        state = { q: '', brand: findBrand(backBrand.dataset.backToBrand) || backBrand.dataset.backToBrand || state.brand, model: '', component: state.component, page: 1 };
        populate(); updateUrl(); render();
        window.scrollTo?.({ top: 0, behavior: 'instant' });
        return;
      }
      const modelStepPick = event.target.closest('[data-model-step-pick]');
      if (modelStepPick) {
        event.preventDefault();
        filtersExpanded = false;
        state = { ...state, q: '', model: modelStepPick.dataset.modelStepPick, page: 1 };
        populate(); updateUrl(); render();
        window.scrollTo?.({ top: 0, behavior: 'instant' });
        return;
      }
      const modelShortcut = event.target.closest('[data-model-shortcut]');
      if (modelShortcut) {
        event.preventDefault();
        filtersExpanded = false;
        state = { ...state, model: modelShortcut.dataset.modelShortcut, page: 1 };
        populate(); updateUrl(); render();
        resultCount.focus();
        return;
      }
      const catalogLink = event.target.closest('a[data-catalog-link]');
      if (catalogLink && !event.metaKey && !event.ctrlKey && !event.shiftKey) {
        event.preventDefault();
        const linked = new URLSearchParams(catalogLink.search);
        entryFlow = linked.get('pieza') ? 'piece' : 'brand';
        filtersExpanded = false;
        state = {q:(linked.get('q') || '').slice(0, 180), brand:findBrand(linked.get('marca') || ''), model:'', component:validFamily(linked.get('pieza')), page:1};
        populate(); updateUrl(); render();
        if (state.component && !state.brand && !state.q && hubCtrl.has(state.component)) window.scrollTo?.({ top: 0, behavior: 'instant' });
        else if (state.brand && !state.component && !state.q && hubCtrl.hasBrandStep) window.scrollTo?.({ top: 0, behavior: 'instant' });
        else document.getElementById('resultados').scrollIntoView({block:'start', behavior:'instant'});
        return;
      }
      const back = event.target.closest('[data-show-showcase]');
      if (back && !event.metaKey && !event.ctrlKey && !event.shiftKey) {
        event.preventDefault();
        entryFlow = 'piece';
        filtersExpanded = false;
        state = {q:'', brand:'', model:'', component:'', page:1};
        populate(); updateUrl(); render();
        window.scrollTo?.({ top: 0, behavior: 'instant' });
        return;
      }
      const shortcut = event.target.closest('[data-brand-shortcut]');
      if (shortcut) { event.preventDefault(); filtersExpanded = false; state = {...state, brand:shortcut.dataset.brandShortcut, model:'', page:1}; populate(); updateUrl(); render(); resultCount.focus(); document.getElementById('results-title').scrollIntoView({block:'start'}); return; }
      const page = event.target.closest('[data-result-page]');
      if (page) { event.preventDefault(); state.page = Number(page.dataset.resultPage); updateUrl(); render(); resultCount.focus(); document.getElementById('results-title').scrollIntoView({behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth', block:'start'}); }
    });
    window.addEventListener('popstate', () => {
      filtersExpanded = false;
      state = parseLocation();
      if (state.brand && !state.component) entryFlow = 'brand';
      else if (state.component && !state.brand) entryFlow = 'piece';
      populate(); render();
    });
    window.addEventListener('resize', renderFilterSummary);
    state = parseLocation();
    populate();
    render();
    if (location.hash === '#resultados' && showcase && !document.getElementById('resultados').hidden) document.getElementById('resultados').scrollIntoView({block:'start'});
  }

  function setupDetailContext() {
    const source = document.querySelector('.repair-source[data-repair-uid]');
    const status = document.getElementById('repair-model-context');
    if (!source || !status) return;
    const sections = [...source.querySelectorAll('.repair-variant[data-model-group][data-model-anchor]')];
    if (!sections.length) return;
    const params = new URLSearchParams(location.search);
    const brand = String(source.dataset.repairBrand || '').trim();
    // An index link selects its own documented variant. A fragment alone would
    // retain the previous ?modelo= value and leave the highlight and general
    // consultation attached to a different vehicle after the visitor changes it.
    // Prepare these destinations even on an initial visit with no query string.
    const indexLinks = [...source.querySelectorAll('a[data-model-group][data-model-anchor]')];
    indexLinks.forEach(link => {
      const group = String(link.dataset.modelGroup || '').trim();
      const anchor = String(link.dataset.modelAnchor || '');
      if (!group || !/^[a-z0-9][a-z0-9_-]*$/i.test(anchor) || !sections.some(section => section.dataset.modelAnchor === anchor && normalize(section.dataset.modelGroup) === normalize(group))) return;
      const url = new URL(link.getAttribute('href') || '#' + anchor, (location.origin || 'https://local.invalid') + location.pathname + location.search);
      if (brand) url.searchParams.set('marca', brand);
      url.searchParams.set('modelo', group);
      url.hash = anchor;
      link.href = url.pathname + '?' + url.searchParams.toString() + url.hash;
    });
    const requestedBrand = (params.get('marca') || '').slice(0, 120).trim();
    const model = (params.get('modelo') || '').slice(0, 120).trim();
    if (!model || (requestedBrand && normalize(requestedBrand) !== normalize(brand))) return;
    const family = MODEL_FAMILIES.find(value => normalize(value.brand) === normalize(brand) && normalize(value.model) === normalize(model) && value.records[source.dataset.repairUid]);
    const reviewed = family?.records[source.dataset.repairUid] || [];
    const matches = sections.filter(section => {
      const aliases = [section.dataset.modelGroup];
      try { if (section.dataset.modelAliases) { const values = JSON.parse(section.dataset.modelAliases); if (Array.isArray(values)) aliases.push(...values.filter(value => typeof value === 'string')); } } catch (_) { /* A damaged optional alias cannot create a match. */ }
      if (aliases.some(value => normalize(value) === normalize(model))) return true;
      return reviewed.some(value => normalize(value.model) === normalize(section.dataset.modelGroup) && value.anchor === section.dataset.modelAnchor);
    });
    if (!matches.length) return;
    sections.forEach(section => {
      section.classList.toggle('is-context-match', matches.includes(section));
      section.classList.toggle('is-context-other', !matches.includes(section));
    });
    indexLinks.forEach(link => {
      link.classList.toggle('is-context-match', matches.some(section => section.dataset.modelAnchor === link.dataset.modelAnchor));
    });
    const label = [brand, model].filter(Boolean).join(' ');
    status.hidden = false;
    status.textContent = family ? 'Tu búsqueda: ' + label + '. Hemos destacado sus versiones documentadas. Compara la información de cada una o consulta si no reconoces tu pieza.' : 'Tu selección: ' + label + '. Hemos destacado su apartado. Puedes revisar también las demás versiones de esta ficha.';
    // Keep a general consultation tied to the visitor's selection. Per-variant
    // links already contain their own model and must remain independent.
    document.querySelectorAll('.contact-card a[href^="/solicitud.html"], .repair-unlisted a[href^="/solicitud.html"]').forEach(link => {
      const url = new URL(link.getAttribute('href'), location.origin || 'https://local.invalid');
      if (!url.searchParams.has('intencion')) url.searchParams.set('tipo', 'consulta');
      if (brand) url.searchParams.set('marca', brand);
      url.searchParams.set('modelo', model);
      link.href = url.pathname + '?' + url.searchParams.toString();
    });
  }

  // A ficha reached from the catalogue passes the visitor's search (vehicle, piece family, a reference, a fault
  // code or free words) to its own consultation buttons for this piece. A button that already names something,
  // such as a variant's model, keeps it. Another brand's vehicle is not carried. The form treats all of it as
  // the visitor's words, never as checked data.
  function carrySearchContext() {
    const source = document.querySelector('.repair-source[data-repair-uid]');
    if (!source) return;
    const params = new URLSearchParams(location.search);
    const requestedBrand = (params.get('marca') || '').trim();
    const otherBrand = requestedBrand && normalize(requestedBrand) !== normalize(String(source.dataset.repairBrand || ''));
    const keys = ['familia', 'consulta', 'referencia', 'codigo', ...(otherBrand ? [] : ['marca', 'modelo'])];
    const context = keys.map(key => [key, (params.get(key) || '').slice(0, 180).trim()]).filter(([, value]) => value);
    if (!context.length) return;
    document.querySelectorAll('a[href^="/solicitud.html"]').forEach(link => {
      const url = new URL(link.getAttribute('href'), location.origin || 'https://local.invalid');
      if (url.searchParams.get('pieza') !== source.dataset.repairUid) return;
      context.forEach(([key, value]) => { if (!url.searchParams.has(key)) url.searchParams.set(key, value); });
      link.href = url.pathname + '?' + url.searchParams.toString();
    });
  }

  // Third-party players load only when the visitor asks for them: until that
  // click no request reaches YouTube or Google Maps. Without JavaScript the
  // video links open YouTube and the map link opens Google Maps. The site's own
  // videos wait for the click as well, so a visit does not download them.
  function setupEmbeds() {
    const sources = {
      youtube: id => /^[\w-]{11}$/.test(id) ? 'https://www.youtube-nocookie.com/embed/' + id + '?autoplay=1&rel=0&playsinline=1' : '',
      map: url => /^https:\/\/www\.google\.com\/maps\/embed\?pb=[\w!%.-]+$/.test(url) ? url : '',
      video: path => /^\/assets\/video\/[\w-]+\.mp4$/.test(path) ? path : ''
    };
    document.querySelectorAll('[data-embed]').forEach(frame => {
      const trigger = frame.querySelector('[data-embed-load]');
      const kind = frame.getAttribute('data-embed');
      const source = (sources[kind] || (() => ''))(frame.getAttribute('data-embed-src') || '');
      if (!trigger || !source) return;
      trigger.hidden = false;
      trigger.addEventListener('click', event => {
        if (event.button > 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        const player = document.createElement(kind === 'video' ? 'video' : 'iframe');
        player.src = source;
        player.title = frame.getAttribute('data-embed-title') || '';
        if (kind === 'video') {
          player.controls = true;
          player.playsInline = true;
          // One video at a time: starting one pauses the other.
          player.addEventListener('play', () => document.querySelectorAll('[data-embed] video').forEach(other => { if (other !== player) other.pause(); }));
        } else {
          player.setAttribute('allow', (kind === 'youtube' ? 'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; ' : '') + 'fullscreen');
          // The site sends no referrer; both players need the page origin to load.
          player.setAttribute('referrerpolicy', 'strict-origin-when-cross-origin');
        }
        frame.classList.add('is-loaded');
        frame.replaceChildren(player);
        player.focus();
        // A refused start leaves the controls on screen, so the visitor can still press play.
        if (kind === 'video') player.play().catch(() => {});
      });
    });
  }

  // Live reference quick-filter inside long reference tables on repair fichas (>5 rows),
  // matching both exact tokens and compacted OEM numbers (ignoring spaces, hyphens and dots).
  function setupTableReferenceFilter() {
    const panels = document.querySelectorAll('.repair-table-details');
    if (!panels.length) return;
    panels.forEach((details, idx) => {
      const scrollWrap = details.querySelector('.repair-table-scroll');
      const table = scrollWrap?.querySelector('table');
      if (!scrollWrap || !table) return;
      const rows = [...table.querySelectorAll('tr')];
      const dataRows = rows.filter(row => !row.querySelector('th'));
      if (dataRows.length <= 5) return;
      const indexed = dataRows.map(row => ({
        row,
        norm: normalize(row.textContent || ''),
        comp: compact(row.textContent || ''),
      }));
      const wrap = document.createElement('div');
      wrap.className = 'repair-table-filter';
      const inputId = 'repair-table-filter-' + (idx + 1);
      const label = document.createElement('label');
      label.className = 'p-visually-hidden';
      label.setAttribute('for', inputId);
      label.textContent = 'Buscar referencia o código en esta tabla';
      const input = document.createElement('input');
      input.type = 'search';
      input.id = inputId;
      input.className = 'repair-table-filter-input';
      input.placeholder = 'Buscar referencia o código en esta tabla…';
      input.autocomplete = 'off';
      const status = document.createElement('span');
      status.className = 'repair-table-filter-count';
      status.setAttribute('aria-live', 'polite');
      wrap.append(label, input, status);
      scrollWrap.before(wrap);
      input.addEventListener('input', () => {
        const raw = input.value.trim();
        const termNorm = normalize(raw);
        const termComp = compact(raw);
        if (!termNorm && !termComp) {
          indexed.forEach(entry => { entry.row.hidden = false; });
          status.textContent = '';
          return;
        }
        let matches = 0;
        indexed.forEach(entry => {
          const hit = (termComp && entry.comp.includes(termComp)) || (termNorm && entry.norm.includes(termNorm));
          entry.row.hidden = !hit;
          if (hit) matches += 1;
        });
        status.textContent = matches
          ? matches + ' de ' + indexed.length + (matches === 1 ? ' coincidencia' : ' coincidencias')
          : 'Sin coincidencias en esta tabla · Consúltanos con una foto';
      });
    });
  }

  setupNavigation();
  setupEmbeds();
  setupCatalogue();
  setupDetailContext();
  carrySearchContext();
  setupTableReferenceFilter();
})();
