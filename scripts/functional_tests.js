#!/usr/bin/env node
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = path.resolve(__dirname, "..");
const context = { window: {} };
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(root, "data/app_data.js"), "utf8"), context);
const data = context.window.NAME_APP_DATA;

const countryMarkers = {
  "Россия": ["россия", "славян", "православ", "русск"],
  "США": ["англосфера", "английск", "американ"],
  "Германия": ["герман", "немец", "германская", "скандинав"],
  "Франция": ["франция", "француз"],
  "Великобритания": ["англосфера", "английск", "британ"],
  "Испания": ["испан", "баск"],
  "Италия": ["итальян"],
  "Португалия": ["португ"],
  "Бразилия": ["португ", "латиноамерикан"],
  "Мексика": ["испан", "латиноамерикан"],
  "Аргентина": ["испан", "латиноамерикан"],
  "Чили": ["испан", "латиноамерикан"],
  "Япония": ["япон"],
  "Корея": ["корей"],
  "Китай": ["китай"],
  "Индия": ["индий"],
  "Арабский мир": ["араб", "мусульман", "персид"],
};

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

function normalize(value) {
  return String(value || "").toLowerCase().replaceAll("ё", "е").trim();
}

function countryScore(row, country) {
  const haystack = normalize([row.culture_region, row.culture_group, row.origin_group].join(" "));
  const markers = countryMarkers[country] || [];
  if (markers.some((marker) => haystack.includes(marker))) return 94;
  if (country === "Международный контекст" && row.origin_group === "иностранное/международное") return 82;
  if (country === "Россия" && row.source_type === "ЕГР ЗАГС") return 74;
  if (row.origin_group === "иностранное/международное") return 52;
  return 38;
}

function dynamicScore(row, country = "Россия") {
  const value =
    Number(row.popularity_score || 0) * 0.12 +
    Number(row.rarity_balance_score || 0) * 0.10 +
    Number(row.sound_fit_score || 60) * 0.12 +
    Number(row.safety_score || 0) * 0.16 +
    countryScore(row, country) * 0.10 +
    Number(row.historical_context_score ?? 82) * 0.14 +
    Number(row.public_association_score ?? 76) * 0.10 +
    Number(row.trend_stability_score || 0) * 0.05 +
    Number(row.meaning_score || 0) * 0.03 +
    Number(row.culture_score || 0) * 0.08;
  return Math.min(Math.max(0, value), Number(row.context_score_cap ?? 100));
}

function searchRows(query) {
  const q = normalize(query);
  return data.candidates.filter((row) =>
    [
      row.name,
      row.name_ru,
      row.name_latin,
      row.passport_latin,
      row.meaning_ru,
      row.meaning_source,
      row.meaning_note,
      row.culture_region,
      row.culture_group,
      row.rhythm_profile,
      row.rhyme_watch,
      row.school_risk_note,
      row.historical_context_note,
      row.public_association_note,
    ]
      .join(" ")
      .toLowerCase()
      .includes(q),
  );
}

function rowsForCountry(country) {
  return data.candidates
    .filter((row) => countryScore(row, country) >= 80)
    .sort((a, b) => dynamicScore(b, country) - dynamicScore(a, country) || a.name.localeCompare(b.name, "ru"));
}

function read(file) {
  return fs.readFileSync(path.join(root, file), "utf8");
}

function main() {
  assert(data.candidates.length > 12000, "candidate dataset is unexpectedly small");
  assert(data.meta.zags_male_count > 7000, "male ZAGS count is unexpectedly small");
  assert(data.meta.zags_female_count > 5000, "female ZAGS count is unexpectedly small");
  assert((data.meta.country_contexts || []).length >= 10, "country contexts are missing");

  for (const name of ["Илья", "Макар", "Адольф"]) {
    assert(searchRows(name).some((row) => row.name === name), `search cannot find ${name}`);
  }

  const maleRows = data.candidates.filter((row) => row.gender_code === "M");
  const femaleRows = data.candidates.filter((row) => row.gender_code === "F");
  assert(maleRows.length > 7000, "male filter has too few rows");
  assert(femaleRows.length > 5000, "female filter has too few rows");

  const adolf = data.candidates.find((row) => row.name === "Адольф");
  assert(adolf, "Адольф is missing from the dataset");
  assert(Number(adolf.overall_score) <= 12, "Адольф must be hard-capped by historical context");
  assert(Number(adolf.historical_context_score) === 0, "Адольф historical score must be zero");
  assert(Number(adolf.context_score_cap) <= 12, "Адольф context cap must stay low");

  const countryExpectations = {
    "Италия": ["итальян"],
    "Франция": ["француз"],
    "США": ["англосфера", "английск"],
    "Япония": ["япон"],
    "Индия": ["индий"],
    "Китай": ["китай"],
    "Корея": ["корей"],
    "Арабский мир": ["араб", "мусульман", "персид"],
  };
  for (const [country, expectedMarkers] of Object.entries(countryExpectations)) {
    const rows = rowsForCountry(country);
    assert(rows.length > 0, `${country}: country filter returns no rows`);
    const topText = normalize(rows.slice(0, 8).map((row) => [row.culture_region, row.culture_group].join(" ")).join(" "));
    assert(
      expectedMarkers.some((marker) => topText.includes(marker)),
      `${country}: top rows do not match expected culture markers`,
    );
  }
  assert(!rowsForCountry("Италия").slice(0, 30).some((row) => row.name === "Ярослав"), "Ярослав appears in Italy top 30");

  const desktopHtml = read("index.html");
  assert(!desktopHtml.includes("<table"), "desktop UI should not use the old wide table");
  assert(!desktopHtml.includes("table-wrap"), "desktop UI should not contain table-wrap");
  assert(desktopHtml.includes("data-preset=\"boys\""), "boys preset is missing");
  assert(desktopHtml.includes("data-preset=\"girls\""), "girls preset is missing");
  assert(!desktopHtml.includes("shortlist"), "mixed-language shortlist label is still present");

  const privateNeedles = [
    "Беднарчик",
    "второго сына",
    "имя первого сына",
    "Андреевич Беднарчик",
    "Андреевна Беднарчик",
    "FAVORITE_MANUAL_NOTES",
  ];
  const publicFiles = [
    "README.md",
    "ROADMAP.md",
    "PROGRESS.md",
    "PUBLIC_RELEASE_AUDIT.md",
    "MEANING_SOURCES.md",
    "index.html",
    "mobile.html",
    "data/metadata.json",
    "data/candidate_scores.csv",
  ];
  for (const file of publicFiles) {
    const text = read(file);
    for (const needle of privateNeedles) {
      assert(!text.includes(needle), `${file} leaks private string: ${needle}`);
    }
  }

  console.log("functional tests passed");
}

main();
