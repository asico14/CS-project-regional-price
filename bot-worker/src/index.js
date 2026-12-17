// The always-on Telegram bot: a Cloudflare Worker (free plan).
//
// Telegram sends every update to POST /telegram (a webhook, checked with a
// secret header). The Worker answers price questions from the public price
// list that GitHub Actions keeps on the "bot-data" branch, and switches
// comments off for channel posts where the editor unticked "comments".
// Publishing the scheduled posts stays with GitHub Actions.
//
// Settings (wrangler.toml and `wrangler secret put`):
//   TELEGRAM_BOT_TOKEN   secret: the bot token from @BotFather
//   WEBHOOK_SECRET       secret: random text Telegram sends back with each update
//   SNAPSHOT_URL         the price list on GitHub
//   DISCUSSION_GROUP_ID  the channel's discussion group (-100...), optional
//   PENDING              KV namespace: comment copies waiting for the price list

import { reply } from "./prices.js";

const SNAPSHOT_TTL_MS = 60 * 1000;
const PENDING_TTL_SECONDS = 2 * 3600;
let cached = { at: 0, data: null };

async function loadSnapshot(env, fresh = false) {
  if (!fresh && cached.data && Date.now() - cached.at < SNAPSHOT_TTL_MS) return cached.data;
  const response = await fetch(env.SNAPSHOT_URL, { cf: { cacheTtl: 60 } });
  if (!response.ok) {
    if (cached.data) return cached.data; // keep answering from the last list
    throw new Error(`price list: HTTP ${response.status}`);
  }
  cached = { at: Date.now(), data: await response.json() };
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

function channelMessageId(message) {
  if (!message.is_automatic_forward) return null;
  if (message.forward_origin && message.forward_origin.message_id) return message.forward_origin.message_id;
  return message.forward_from_message_id || null;
}

async function handleUpdate(update, env) {
  const message = update.message;
  if (!message) return;
  const chatId = String(message.chat.id);

  // A channel post copied into the discussion group: delete the copy when
  // the post has comments switched off (that removes its comment thread).
  if (env.DISCUSSION_GROUP_ID && chatId === String(env.DISCUSSION_GROUP_ID)) {
    const channelId = channelMessageId(message);
    if (channelId === null) return;
    const snapshot = await loadSnapshot(env, true);
    const allowed = snapshot.comments ? snapshot.comments[String(channelId)] : undefined;
    if (allowed === 0) {
      await telegram(env, "deleteMessage", { chat_id: message.chat.id, message_id: message.message_id });
    } else if (allowed === undefined && env.PENDING) {
      // The price list may not know this post yet: decide in a few minutes.
      await env.PENDING.put(`${message.chat.id}:${message.message_id}`, String(channelId),
        { expirationTtl: PENDING_TTL_SECONDS });
    }
    return;
  }

  const text = message.text;
  if (!text) return;
  const snapshot = await loadSnapshot(env);
  const answer = reply(snapshot, text, message.chat.type === "private");
  if (answer) {
    await telegram(env, "sendMessage", {
      chat_id: message.chat.id,
      text: answer,
      reply_to_message_id: message.chat.type === "private" ? undefined : message.message_id,
    });
  }
}

/** Every 5 minutes: decide the comment copies the price list did not know. */
async function resolvePending(env) {
  if (!env.PENDING) return;
  const list = await env.PENDING.list();
  if (!list.keys.length) return;
  const snapshot = await loadSnapshot(env, true);
  for (const { name } of list.keys) {
    const channelId = await env.PENDING.get(name);
    const allowed = snapshot.comments ? snapshot.comments[channelId] : undefined;
    if (allowed === undefined) continue; // still unknown; it expires by itself
    if (allowed === 0) {
      const [chat, messageId] = name.split(":");
      await telegram(env, "deleteMessage", { chat_id: chat, message_id: Number(messageId) });
    }
    await env.PENDING.delete(name);
  }
}

/** One-time setup: point Telegram at this Worker and set the command menu. */
async function setup(url, env) {
  if (url.searchParams.get("key") !== env.WEBHOOK_SECRET) {
    return new Response("forbidden", { status: 403 });
  }
  const webhook = await telegram(env, "setWebhook", {
    url: `${url.origin}/telegram`,
    secret_token: env.WEBHOOK_SECRET,
    allowed_updates: ["message"],
  });
  const commands = await telegram(env, "setMyCommands", {
    commands: [
      { command: "narx", description: "Mahsulot qayerda arzon: /narx sut" },
      { command: "aksiya", description: "Hozirgi aksiyalar" },
      { command: "start", description: "Bot haqida" },
    ],
  });
  const info = await telegram(env, "getWebhookInfo", {});
  return Response.json({ webhook, commands, info: { url: info.result && info.result.url } });
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname === "/setup") return setup(url, env);
    if (url.pathname === "/telegram" && request.method === "POST") {
      if (request.headers.get("X-Telegram-Bot-Api-Secret-Token") !== env.WEBHOOK_SECRET) {
        return new Response("forbidden", { status: 403 });
      }
      const update = await request.json();
      // Answer Telegram at once; the reply is sent in the background.
      ctx.waitUntil(handleUpdate(update, env).catch((error) => console.log(String(error))));
      return new Response("ok");
    }
    return new Response("Regional Price & Deals bot is running.");
  },

  async scheduled(event, env, ctx) {
    ctx.waitUntil(resolvePending(env).catch((error) => console.log(String(error))));
  },
};
