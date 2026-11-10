export const CATEGORY_MAX_LENGTH = 50;
export const UNCATEGORIZED = "Belum dikategorikan";




export const CATEGORY_PRESETS = Object.freeze([
  UNCATEGORIZED,
  "Penjualan",
  "Jasa",
  "Pendapatan lain",
  "Modal usaha",
  "Bahan baku",
  "Operasional",
  "Gaji karyawan",
  "Sewa",
  "Listrik & air",
  "Transportasi",
  "Perawatan alat",
  "Pajak",
  "Lainnya",
]);

export function normalizeCategory(value) {
  const text = String(value ?? "").trim().slice(0, CATEGORY_MAX_LENGTH);
  if (!text) return null;
  const preset = CATEGORY_PRESETS.find(
    (candidate) => candidate.toLowerCase() === text.toLowerCase(),
  );
  return preset || text;
}

export function categoryLabel(value) {
  const text = String(value ?? "").trim();
  return text || UNCATEGORIZED;
}



export const CATEGORY_ICONS = Object.freeze({
  [UNCATEGORIZED]: "🏷️",
  "Penjualan": "🛒",
  "Jasa": "🤝",
  "Pendapatan lain": "💸",
  "Modal usaha": "💼",
  "Bahan baku": "📦",
  "Operasional": "⚙️",
  "Gaji karyawan": "👥",
  "Sewa": "🏢",
  "Listrik & air": "💡",
  "Transportasi": "🚚",
  "Perawatan alat": "🔧",
  "Pajak": "🧾",
  "Lainnya": "📌",
});



export function categoryIcon(value) {
  const normalized = normalizeCategory(value) ?? categoryLabel(value);
  return CATEGORY_ICONS[normalized] ?? "";
}



export function categoryPresentation(value) {
  const label = categoryLabel(value);
  const icon = categoryIcon(value);
  return icon ? `${icon} ${label}` : label;
}




export function categoryFromChoice(selected, custom) {
  const customValue = normalizeCategory(custom);
  if (customValue) return customValue;
  return normalizeCategory(selected);
}

export const MAX_CUSTOM_CATEGORIES = 30;

function categoryKey(value) {
  return String(value ?? "").trim().toLocaleLowerCase("id-ID");
}

export function customCategoriesFrom(values = []) {
  const seen = new Set(CATEGORY_PRESETS.map(categoryKey));
  const result = [];
  values.forEach((value) => {
    const category = normalizeCategory(value);
    const key = categoryKey(category);
    if (!category || seen.has(key)) return;
    seen.add(key);
    result.push(category);
  });
  return result.slice(0, MAX_CUSTOM_CATEGORIES);
}

export function mergeCategoryOptions(customCategories = []) {
  const custom = customCategoriesFrom(customCategories)
    .sort((left, right) => left.localeCompare(right, "id"));
  return [...CATEGORY_PRESETS, ...custom];
}

export function findCategoryOption(value, options = CATEGORY_PRESETS) {
  const key = categoryKey(value);
  if (!key) return null;
  return options.find((option) => categoryKey(option) === key) ?? null;
}
