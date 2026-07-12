#!/usr/bin/env node
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = path.resolve(__dirname, "..");
const context = { window: {} };
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(root, "data", "app_data.js"), "utf8"), context);

const fields = [
  "name", "gender_code", "gender_name", "display_latin", "passport_latin",
  "meaning_ru", "culture_group", "origin_group", "source_type", "zags_gender_rank",
];
const rows = context.window.NAME_APP_DATA.candidates.map((row) =>
  fields.map((field) => row[field] || ""),
);
const output = `/* Generated from data/app_data.js by scripts/build_search_data.js. */\nwindow.SEARCH_NAME_DATA = ${JSON.stringify(rows)};\n`;
fs.writeFileSync(path.join(root, "data", "search_data.js"), output);
