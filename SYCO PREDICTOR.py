/**
 * BDG WINGO PREDICTION BOT (Node.js)
 * Converted from Python (aiogram) to JavaScript
 */

const TelegramBot = require("node-telegram-bot-api");
const sqlite3 = require("sqlite3").verbose();
const moment = require("moment-timezone");

// ================= CONFIG =================
const BOT_TOKEN = "7699472556:AAHrJl8lGdKmg-GlNdDQpZDkt73zZhwK65o";
const ADMIN_IDS = [7741897793];
const CHANNEL_USERNAME = "@codes_by_kohli";

const PREDICTION_COST = 1;
const BIG_RANGE = [5, 6, 7, 8, 9];
const SMALL_RANGE = [0, 1, 2, 3, 4];

const MAINTENANCE_MODE = false;
const PREDICTION_ENABLED = true;

const DB_NAME = "./bdg_wingo.db";

// ================= BOT =================
const bot = new TelegramBot(BOT_TOKEN, { polling: true });

// ================= DATABASE =================
const db = new sqlite3.Database(DB_NAME);

function initDatabase() {
  db.serialize(() => {
    db.run(`
      CREATE TABLE IF NOT EXISTS users (
        telegram_id INTEGER UNIQUE,
        username TEXT,
        full_name TEXT,
        bdg_uid TEXT,
        coins INTEGER DEFAULT 100,
        key_used TEXT,
        key_expiry TEXT,
        is_banned INTEGER DEFAULT 0,
        history_enabled INTEGER DEFAULT 1,
        join_date TEXT DEFAULT CURRENT_TIMESTAMP
      )
    `);

    db.run(`
      CREATE TABLE IF NOT EXISTS keys (
        key_text TEXT UNIQUE,
        coins INTEGER,
        expires_at TEXT,
        used_by INTEGER,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
      )
    `);

    db.run(`
      CREATE TABLE IF NOT EXISTS predictions (
        telegram_id INTEGER,
        period TEXT,
        prediction TEXT,
        number INTEGER,
        confidence INTEGER,
        mode TEXT,
        timestamp TEXT DEFAULT CURRENT_TIMESTAMP
      )
    `);
  });
}
initDatabase();

// ================= HELPERS =================
function isAdmin(id) {
  return ADMIN_IDS.includes(id);
}

function calculatePeriod(mode) {
  const now = moment.utc();
  if (mode === "1min") {
    const totalMinutes = Math.floor(
      moment.duration(now.diff(moment("2024-01-01"))).asMinutes()
    );
    return `${now.format("YYYYMMDD")}${String(totalMinutes).padStart(4, "0")}`;
  } else {
    const total = Math.floor(
      moment.duration(now.diff(moment("2024-01-01"))).asSeconds() / 30
    );
    return `${now.format("YYYYMMDD")}${String(total).padStart(5, "0")}`;
  }
}

function randomPrediction() {
  const number = Math.floor(Math.random() * 10);
  const type = BIG_RANGE.includes(number) ? "BIG" : "SMALL";
  return {
    number,
    type,
    confidence: 65 + Math.floor(Math.random() * 20),
  };
}

// ================= START =================
bot.onText(/\/start/, async (msg) => {
  const chatId = msg.chat.id;

  if (MAINTENANCE_MODE && !isAdmin(chatId)) {
    return bot.sendMessage(chatId, "🚧 Bot under maintenance");
  }

  db.run(
    `INSERT OR IGNORE INTO users (telegram_id, username, full_name)
     VALUES (?, ?, ?)`,
    [chatId, msg.from.username || "", msg.from.first_name]
  );

  bot.sendMessage(
    chatId,
    `👋 Welcome to *BDG Wingo Predictor*

📌 Commands:
• /setuid <uid>
• /login <key>
• /predict_1min
• /predict_30sec
• /balance
• /history`,
    { parse_mode: "Markdown" }
  );
});

// ================= SET UID =================
bot.onText(/\/setuid (.+)/, (msg, match) => {
  const uid = match[1];
  const chatId = msg.chat.id;

  db.run(
    `UPDATE users SET bdg_uid=? WHERE telegram_id=?`,
    [uid, chatId],
    () => bot.sendMessage(chatId, `✅ UID Set: ${uid}`)
  );
});

// ================= LOGIN =================
bot.onText(/\/login (.+)/, (msg, match) => {
  const key = match[1];
  const chatId = msg.chat.id;

  db.get(
    `SELECT * FROM keys WHERE key_text=? AND used_by IS NULL`,
    [key],
    (err, row) => {
      if (!row) return bot.sendMessage(chatId, "❌ Invalid key");

      if (moment(row.expires_at).isBefore(moment())) {
        return bot.sendMessage(chatId, "❌ Key expired");
      }

      db.run(
        `UPDATE keys SET used_by=? WHERE key_text=?`,
        [chatId, key]
      );

      db.run(
        `UPDATE users SET coins = coins + ?, key_used=?, key_expiry=? WHERE telegram_id=?`,
        [row.coins, key, row.expires_at, chatId]
      );

      bot.sendMessage(
        chatId,
        `✅ Login Successful
💰 Coins Added: ${row.coins}
📅 Expires: ${row.expires_at}`
      );
    }
  );
});

// ================= BALANCE =================
bot.onText(/\/balance/, (msg) => {
  const chatId = msg.chat.id;
  db.get(
    `SELECT coins, key_expiry FROM users WHERE telegram_id=?`,
    [chatId],
    (err, row) => {
      if (!row) return;
      bot.sendMessage(
        chatId,
        `💰 Coins: ${row.coins}
🔑 Expiry: ${row.key_expiry || "No Key"}`
      );
    }
  );
});

// ================= PREDICTION =================
function handlePrediction(msg, mode) {
  const chatId = msg.chat.id;

  if (!PREDICTION_ENABLED) {
    return bot.sendMessage(chatId, "❌ Predictions disabled");
  }

  db.get(
    `SELECT * FROM users WHERE telegram_id=?`,
    [chatId],
    (err, user) => {
      if (!user) return;
      if (!user.bdg_uid) return bot.sendMessage(chatId, "❌ Set UID first");
      if (!user.key_expiry || moment(user.key_expiry).isBefore(moment()))
        return bot.sendMessage(chatId, "❌ Login with key");
      if (user.coins < PREDICTION_COST)
        return bot.sendMessage(chatId, "❌ Insufficient coins");

      const period = calculatePeriod(mode);
      const pred = randomPrediction();

      db.run(
        `INSERT INTO predictions VALUES (?,?,?,?,?,?,CURRENT_TIMESTAMP)`,
        [
          chatId,
          period,
          pred.type,
          pred.number,
          pred.confidence,
          mode,
        ]
      );

      db.run(
        `UPDATE users SET coins = coins - ? WHERE telegram_id=?`,
        [PREDICTION_COST, chatId]
      );

      bot.sendMessage(
        chatId,
        `🎯 *BDG Wingo ${mode.toUpperCase()}*
⏳ Period: ${period}
🔮 Prediction: ${pred.type} (${pred.number})
📊 Confidence: ${pred.confidence}%`,
        { parse_mode: "Markdown" }
      );
    }
  );
}

bot.onText(/\/predict_1min/, (msg) => handlePrediction(msg, "1min"));
bot.onText(/\/predict_30sec/, (msg) => handlePrediction(msg, "30sec"));

// ================= HISTORY =================
bot.onText(/\/history/, (msg) => {
  const chatId = msg.chat.id;
  db.all(
    `SELECT period, prediction, number, mode FROM predictions
     WHERE telegram_id=? ORDER BY timestamp DESC LIMIT 5`,
    [chatId],
    (err, rows) => {
      if (!rows.length)
        return bot.sendMessage(chatId, "📭 No history");

      let text = "📜 *Last Predictions*\n\n";
      rows.forEach((r) => {
        text += `⏳ ${r.period}
🎯 ${r.prediction} (${r.number}) - ${r.mode}\n\n`;
      });

      bot.sendMessage(chatId, text, { parse_mode: "Markdown" });
    }
  );
});

// ================= ADMIN =================
bot.onText(/\/addkey (.+) (\d+) (\d+)/, (msg, match) => {
  if (!isAdmin(msg.chat.id)) return;

  const key = match[1];
  const coins = parseInt(match[2]);
  const days = parseInt(match[3]);
  const expiry = moment().add(days, "days").format("YYYY-MM-DD HH:mm:ss");

  db.run(
    `INSERT INTO keys VALUES (?,?,?,?,CURRENT_TIMESTAMP)`,
    [key, coins, expiry, null],
    (err) => {
      if (err) return bot.sendMessage(msg.chat.id, "❌ Key exists");
      bot.sendMessage(
        msg.chat.id,
        `✅ Key Created\n🔑 ${key}\n💰 ${coins}\n📅 ${expiry}`
      );
    }
  );
});

bot.onText(/\/stats/, (msg) => {
  if (!isAdmin(msg.chat.id)) return;

  db.get(`SELECT COUNT(*) as total FROM users`, (e, u) => {
    db.get(`SELECT COUNT(*) as keys FROM keys`, (e2, k) => {
      bot.sendMessage(
        msg.chat.id,
        `📊 *Bot Stats*
👥 Users: ${u.total}
🔑 Keys: ${k.keys}`,
        { parse_mode: "Markdown" }
      );
    });
  });
});

// ================= READY =================
console.log("🤖 BDG Wingo Bot is running...");
