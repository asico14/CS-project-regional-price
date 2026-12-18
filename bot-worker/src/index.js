// The always-on Telegram bot and the public website: one Cloudflare
// Worker (free plan).
//
//   POST /telegram   updates from Telegram (webhook, checked with a secret
//                    header): messages and button presses
//   GET  /           the website (also the bot's mini app inside Telegram)
//   GET  /app.js     the website's script (shares the bot's search code)
//   GET  /data.json  the price list, from GitHub (bot-data branch)
//   GET  /setup      one-time: point Telegram here, set menu and buttons
//
// Settings (wrangler.toml and `wrangler secret put`):
//   TELEGRAM_BOT_TOKEN   secret: the bot token from @BotFather
//   WEBHOOK_SECRET       secret: random text Telegram sends with each update
//   SNAPSHOT_URL         the price list on GitHub
//   PHOTO_BASE           where the public pack photos are (GitHub)
//   DISCUSSION_GROUP_ID  the channel's discussion group (-100...), optional
//   CHANNEL_URL, BOT_URL links shown on the website
//   PENDING              KV namespace: comment copies to decide later, and
//                        each person's chosen city

import {
  prepare, today, mainMenu, screenForText, screenForButton, citiesScreen,
} from "./prices.js";
import { searchLib } from "./search.js";
import { PAGE_HTML, appScript } from "./site.js";

// Keep the parsed list (and its search index) for 5 minutes per instance.
const SNAPSHOT_TTL_MS = 5 * 60 * 1000;
const PENDING_TTL_SECONDS = 2 * 3600;
let cached = { at: 0, data: null, raw: null };

async function loadSnapshot(env, fresh = false) {
  if (!fresh && cached.data && Date.now() - cached.at < SNAPSHOT_TTL_MS) return cached.data;
  const response = await fetch(env.SNAPSHOT_URL, { cf: { cacheTtl: 60 } });
  if (!response.ok) {
    if (cached.data) return cached.data; // keep answering from the last list
    throw new Error(`price list: HTTP ${response.status}`);
  }
  const raw = await response.text();
  cached = { at: Date.now(), data: prepare(JSON.parse(raw)), raw };
  return cached.data;
}

async function telegram(env, method, body) {
  const response = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/${method}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  return response.json();
}

function siteUrl(env, origin) {
  return env.SITE_URL || origin + "/";
}

// --- the person's chosen city (KV) --------------------------------------------

async function getCity(env, userId) {
  if (!env.PENDING || !userId) return null;
  const value = await env.PENDING.get(`city:${userId}`);
  return value === null || value === "-1" ? null : Number(value);
}

async function setCity(env, userId, city) {
  if (!env.PENDING || !userId) return;
  await env.PENDING.put(`city:${userId}`, String(city === null ? -1 : city));
}

// --- Telegram ------------------------------------------------------------------

function channelMessageId(message) {
  if (!message.is_automatic_forward) return null;
  if (message.forward_origin && message.forward_origin.message_id) return message.forward_origin.message_id;
  return message.forward_from_message_id || null;
}

async function handleComments(message, env) {
  const channelId = channelMessageId(message);
  if (channelId === null) return;
  const snapshot = await loadSnapshot(env, true);
  const allowed = snapshot.comments ? snapshot.comments[String(channelId)] : undefined;
  if (allowed === 0) {
    await telegram(env, "deleteMessage", { chat_id: message.chat.id, message_id: message.message_id });
  } else if (allowed === undefined && env.PENDING) {
    // The price list may not know this post yet: decide in a few minutes.
    await env.PENDING.put(`fwd:${message.chat.id}:${message.message_id}`, String(channelId),
      { expirationTtl: PENDING_TTL_SECONDS });
  }
}

async function handleMessage(message, env, origin) {
  const chatId = String(message.chat.id);
  if (env.DISCUSSION_GROUP_ID && chatId === String(env.DISCUSSION_GROUP_ID)) {
    return handleComments(message, env);
  }
  if (!message.text) return;
  const isPrivate = message.chat.type === "private";
  const snapshot = await loadSnapshot(env);
  const city = await getCity(env, message.from && message.from.id);
  const screen = screenForText(snapshot, message.text, isPrivate, city, today(), siteUrl(env, origin));
  if (!screen) return;
  if (screen.menu && isPrivate) {
    // The welcome comes with the menu buttons under the message box.
    await telegram(env, "sendMessage", {
      chat_id: message.chat.id, text: screen.text, reply_markup: mainMenu(siteUrl(env, origin)),
    });
    return;
  }
  await telegram(env, "sendMessage", {
    chat_id: message.chat.id,
    text: screen.text,
    reply_to_message_id: isPrivate ? undefined : message.message_id,
    reply_markup: screen.keyboard ? { inline_keyboard: screen.keyboard } : undefined,
    link_preview_options: { is_disabled: true },
  });
}

async function handleButton(query, env, origin) {
  const snapshot = await loadSnapshot(env);
  const userId = query.from && query.from.id;
  let city = await getCity(env, userId);
  let screen;
  let notice;
  if (String(query.data).startsWith("city:")) {
    const index = Number(query.data.slice(5));
    city = index >= 0 && index < snapshot.cities.length ? index : null;
    await setCity(env, userId, city);
    notice = city === null ? "📍 Barcha shaharlar" : `📍 ${snapshot.cities[city]}`;
    screen = citiesScreen(snapshot, city);
    screen = { ...screen, text: `${notice} tanlandi. Endi narxlar shu bo'yicha ko'rsatiladi.\n\n${screen.text}` };
  } else {
    screen = screenForButton(snapshot, query.data, city, today(), siteUrl(env, origin));
  }
  await telegram(env, "answerCallbackQuery", { callback_query_id: query.id, text: notice });
  if (!screen || !query.message) return;
  // Edit the same message, so paging through results does not flood the chat.
  const result = await telegram(env, "editMessageText", {
    chat_id: query.message.chat.id,
    message_id: query.message.message_id,
    text: screen.text,
    reply_markup: screen.keyboard ? { inline_keyboard: screen.keyboard } : undefined,
    link_preview_options: { is_disabled: true },
  });
  if (!result.ok && !String(result.description || "").includes("not modified")) {
    await telegram(env, "sendMessage", {
      chat_id: query.message.chat.id, text: screen.text,
      reply_markup: screen.keyboard ? { inline_keyboard: screen.keyboard } : undefined,
    });
  }
}

async function handleUpdate(update, env, origin) {
  if (update.callback_query) return handleButton(update.callback_query, env, origin);
  if (update.message) return handleMessage(update.message, env, origin);
}

/** Every 5 minutes: decide the comment copies the price list did not know. */
async function resolvePending(env) {
  if (!env.PENDING) return;
  const list = await env.PENDING.list({ prefix: "fwd:" });
  if (!list.keys.length) return;
  const snapshot = await loadSnapshot(env, true);
  for (const { name } of list.keys) {
    const channelId = await env.PENDING.get(name);
    const allowed = snapshot.comments ? snapshot.comments[channelId] : undefined;
    if (allowed === undefined) continue; // still unknown; it expires by itself
    if (allowed === 0) {
      const [, chat, messageId] = name.split(":");
      await telegram(env, "deleteMessage", { chat_id: chat, message_id: Number(messageId) });
    }
    await env.PENDING.delete(name);
  }
}

/** One-time setup: webhook, command menu and the "open website" button. */
async function setup(url, env) {
  if (url.searchParams.get("key") !== env.WEBHOOK_SECRET) {
    return new Response("forbidden", { status: 403 });
  }
  const site = siteUrl(env, url.origin);
  const webhook = await telegram(env, "setWebhook", {
    url: `${url.origin}/telegram`,
    secret_token: env.WEBHOOK_SECRET,
    allowed_updates: ["message", "callback_query"],
  });
  const commands = await telegram(env, "setMyCommands", {
    commands: [
      { command: "start", description: "Menyu" },
      { command: "narx", description: "Mahsulot qidirish: /narx sut" },
      { command: "aksiya", description: "Hozirgi aksiyalar" },
      { command: "toifalar", description: "Toifalar" },
      { command: "shahar", description: "Shaharni tanlash" },
    ],
  });
  const menuButton = await telegram(env, "setChatMenuButton", {
    menu_button: { type: "web_app", text: "🛒 Narxlar", web_app: { url: site } },
  });
  const description = await telegram(env, "setMyShortDescription", {
    short_description: "Farg'ona vodiysi do'konlaridagi narxlar: qayerda arzon, aksiyalar.",
  });
  return Response.json({ webhook, commands, menuButton, description });
}

// --- website -----------------------------------------------------------------

function html(env) {
  return new Response(PAGE_HTML
    .replaceAll("{{CHANNEL_URL}}", env.CHANNEL_URL || "https://t.me/RegionalPrice")
    .replaceAll("{{BOT_URL}}", env.BOT_URL || "https://t.me/narxlarimbot"), {
    headers: { "content-type": "text/html; charset=utf-8", "cache-control": "public, max-age=300" },
  });
}

function script(env) {
  return new Response(appScript(searchLib.toString(), env.PHOTO_BASE || ""), {
    headers: { "content-type": "text/javascript; charset=utf-8", "cache-control": "public, max-age=300" },
  });
}

async function data(env) {
  await loadSnapshot(env);
  return new Response(cached.raw, {
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "public, max-age=60" },
  });
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname === "/telegram" && request.method === "POST") {
      if (request.headers.get("X-Telegram-Bot-Api-Secret-Token") !== env.WEBHOOK_SECRET) {
        return new Response("forbidden", { status: 403 });
      }
      const update = await request.json();
      // Answer Telegram at once; the reply is sent in the background.
      ctx.waitUntil(handleUpdate(update, env, url.origin).catch((error) => console.log(String(error))));
      return new Response("ok");
    }
    if (url.pathname === "/setup") return setup(url, env);
    if (url.pathname === "/app.js") return script(env);
    if (url.pathname === "/data.json") return data(env);
    if (url.pathname === "/" || url.pathname === "/index.html") return html(env);
    return new Response("Not found", { status: 404 });
  },

  async scheduled(event, env, ctx) {
    ctx.waitUntil(resolvePending(env).catch((error) => console.log(String(error))));
  },
};
