#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BDG WINGO PREDICTION BOT
Complete system with key management, coins, predictions, and admin controls
"""

import asyncio
import json
import logging
import sqlite3
import time
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional, Union
from enum import Enum
import pytz

from aiogram import Bot, Dispatcher, types
from aiogram.contrib.fsm_storage.memory import MemoryStorage
from aiogram.utils import executor
from aiogram.dispatcher import FSMContext
from aiogram.dispatcher.filters.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.exceptions import ChatNotFound, BotBlocked

# ===== CONFIGURATION =====
BOT_TOKEN = "7699472556:AAHrJl8lGdKmg-GlNdDQpZDkt73zZhwK65o"
ADMIN_IDS = [7741897793]  # Replace with your Telegram ID
CHANNEL_USERNAME = "@codes_by_kohli"  # Optional: for force join feature

# Game Configuration
PREDICTION_COST = 1  # Coins per prediction
BIG_RANGE = [5, 6, 7, 8, 9]
SMALL_RANGE = [0, 1, 2, 3, 4]

# Bot Configuration
MAINTENANCE_MODE = False
PREDICTION_ENABLED = True
AUTO_DELETE_OLD_MSGS = True

# ===== DATABASE SETUP =====
DB_NAME = "bdg_wingo.db"

def init_database():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Users table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            telegram_id INTEGER UNIQUE,
            bdg_uid TEXT UNIQUE,
            username TEXT,
            full_name TEXT,
            coins INTEGER DEFAULT 100,
            key_used TEXT,
            key_expiry DATETIME,
            is_premium BOOLEAN DEFAULT 0,
            is_banned BOOLEAN DEFAULT 0,
            history_enabled BOOLEAN DEFAULT 1,
            join_date DATETIME DEFAULT CURRENT_TIMESTAMP,
            last_active DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Keys table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS keys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key_text TEXT UNIQUE,
            coins INTEGER DEFAULT 100,
            expires_at DATETIME,
            used_by INTEGER,
            used_at DATETIME,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            created_by INTEGER,
            is_active BOOLEAN DEFAULT 1,
            FOREIGN KEY (used_by) REFERENCES users(telegram_id)
        )
    ''')
    
    # Predictions table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS predictions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            period TEXT,
            prediction_type TEXT,
            prediction_value TEXT,
            game_mode TEXT,
            telegram_id INTEGER,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            result TEXT,
            confidence INTEGER,
            FOREIGN KEY (telegram_id) REFERENCES users(telegram_id)
        )
    ''')
    
    # Results table (for pattern analysis)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            period TEXT UNIQUE,
            result_number INTEGER,
            result_type TEXT,
            game_mode TEXT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Logs table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT,
            user_id INTEGER,
            details TEXT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Admin actions table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS admin_actions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_id INTEGER,
            action TEXT,
            target_id INTEGER,
            details TEXT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    conn.commit()
    conn.close()

# ===== STATES =====
class UserStates(StatesGroup):
    waiting_for_key = State()
    waiting_for_uid = State()
    waiting_for_broadcast = State()
    waiting_for_key_creation = State()
    waiting_for_coins_addition = State()
    waiting_for_coins_removal = State()

# ===== PREDICTION ENGINE =====
class PredictionEngine:
    def __init__(self):
        self.prediction_cache = {}
        self.last_results = {}
        
    def calculate_period(self, game_mode: str) -> str:
        """Calculate current period based on server time"""
        now = datetime.now(pytz.UTC)
        
        if game_mode == "1min":
            # Every minute starting from epoch
            total_minutes = int((now - datetime(2024, 1, 1, tzinfo=pytz.UTC)).total_seconds() / 60)
            return f"{now.strftime('%Y%m%d')}{str(total_minutes).zfill(4)}"
        else:  # 30sec mode
            total_30s = int((now - datetime(2024, 1, 1, tzinfo=pytz.UTC)).total_seconds() / 30)
            return f"{now.strftime('%Y%m%d')}{str(total_30s).zfill(5)}"
    
    def generate_prediction(self, game_mode: str, period: str) -> Dict:
        """Generate prediction based on patterns"""
        if period in self.prediction_cache:
            return self.prediction_cache[period]
        
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        
        # Get last 20 results for pattern analysis
        cursor.execute('''
            SELECT result_number, result_type 
            FROM results 
            WHERE game_mode = ? 
            ORDER BY timestamp DESC LIMIT 20
        ''', (game_mode,))
        results = cursor.fetchall()
        
        prediction = self._analyze_patterns(results, game_mode)
        
        # Cache the prediction for this period
        self.prediction_cache[period] = prediction
        
        conn.close()
        return prediction
    
    def _analyze_patterns(self, results: List[Tuple], game_mode: str) -> Dict:
        """Analyze patterns from historical results"""
        if not results:
            # No history, generate random but weighted
            import random
            number = random.randint(0, 9)
            pred_type = "BIG" if number in BIG_RANGE else "SMALL"
            confidence = random.randint(60, 85)
        else:
            # Convert to lists
            numbers = [r[0] for r in results]
            types = [r[1] for r in results]
            
            # Analyze streaks
            last_5_types = types[:5]
            last_5_numbers = numbers[:5]
            
            # Check for streaks
            if len(set(last_5_types)) == 1:  # All same type
                # High chance of reversal
                reversal_type = "SMALL" if last_5_types[0] == "BIG" else "BIG"
                number = self._get_number_for_type(reversal_type)
                confidence = 75
            else:
                # Analyze number frequency
                from collections import Counter
                freq = Counter(numbers[:10])
                least_common = freq.most_common()[-1][0] if freq else random.randint(0, 9)
                number = least_common
                pred_type = "BIG" if number in BIG_RANGE else "SMALL"
                confidence = 70
        
        return {
            "number": number,
            "type": pred_type if 'pred_type' in locals() else ("BIG" if number in BIG_RANGE else "SMALL"),
            "confidence": confidence
        }
    
    def _get_number_for_type(self, pred_type: str) -> int:
        import random
        if pred_type == "BIG":
            return random.choice(BIG_RANGE)
        else:
            return random.choice(SMALL_RANGE)

# ===== DATABASE MANAGER =====
class DatabaseManager:
    @staticmethod
    def get_user(telegram_id: int):
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM users WHERE telegram_id = ?', (telegram_id,))
        user = cursor.fetchone()
        conn.close()
        return user
    
    @staticmethod
    def create_user(telegram_id: int, username: str, full_name: str):
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        try:
            cursor.execute('''
                INSERT OR IGNORE INTO users (telegram_id, username, full_name, coins, join_date)
                VALUES (?, ?, ?, 100, CURRENT_TIMESTAMP)
            ''', (telegram_id, username, full_name))
            conn.commit()
        except Exception as e:
            print(f"Error creating user: {e}")
        finally:
            conn.close()
    
    @staticmethod
    def update_user_coins(telegram_id: int, amount: int):
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute('UPDATE users SET coins = coins + ? WHERE telegram_id = ?', (amount, telegram_id))
        conn.commit()
        conn.close()
    
    @staticmethod
    def set_user_uid(telegram_id: int, bdg_uid: str):
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute('UPDATE users SET bdg_uid = ? WHERE telegram_id = ?', (bdg_uid, telegram_id))
        conn.commit()
        conn.close()
    
    @staticmethod
    def use_key(key_text: str, telegram_id: int):
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        
        # Check if key exists and is valid
        cursor.execute('''
            SELECT coins, expires_at, is_active 
            FROM keys 
            WHERE key_text = ? AND used_by IS NULL
        ''', (key_text,))
        key_data = cursor.fetchone()
        
        if not key_data:
            conn.close()
            return None
        
        coins, expires_at, is_active = key_data
        
        # Check if key is expired
        if expires_at and datetime.strptime(expires_at, '%Y-%m-%d %H:%M:%S') < datetime.now():
            conn.close()
            return "expired"
        
        if not is_active:
            conn.close()
            return "inactive"
        
        # Mark key as used
        cursor.execute('''
            UPDATE keys 
            SET used_by = ?, used_at = CURRENT_TIMESTAMP 
            WHERE key_text = ?
        ''', (telegram_id, key_text))
        
        # Update user
        cursor.execute('''
            UPDATE users 
            SET key_used = ?, key_expiry = ?, coins = coins + ?, last_active = CURRENT_TIMESTAMP
            WHERE telegram_id = ?
        ''', (key_text, expires_at, coins, telegram_id))
        
        conn.commit()
        conn.close()
        
        return {
            "coins": coins,
            "expires_at": expires_at
        }
    
    @staticmethod
    def create_key(key_text: str, coins: int, expires_at: str, created_by: int):
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        
        try:
            cursor.execute('''
                INSERT INTO keys (key_text, coins, expires_at, created_by)
                VALUES (?, ?, ?, ?)
            ''', (key_text, coins, expires_at, created_by))
            conn.commit()
            success = True
        except sqlite3.IntegrityError:
            success = False
        
        conn.close()
        return success
    
    @staticmethod
    def add_prediction(telegram_id: int, period: str, prediction_type: str, 
                      prediction_value: str, game_mode: str, confidence: int):
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO predictions 
            (telegram_id, period, prediction_type, prediction_value, game_mode, confidence)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (telegram_id, period, prediction_type, prediction_value, game_mode, confidence))
        
        # Deduct coins
        cursor.execute('UPDATE users SET coins = coins - ? WHERE telegram_id = ?', 
                      (PREDICTION_COST, telegram_id))
        
        conn.commit()
        conn.close()
    
    @staticmethod
    def get_user_predictions(telegram_id: int, limit: int = 10):
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT period, prediction_type, prediction_value, game_mode, timestamp, result
            FROM predictions 
            WHERE telegram_id = ? 
            ORDER BY timestamp DESC 
            LIMIT ?
        ''', (telegram_id, limit))
        predictions = cursor.fetchall()
        conn.close()
        return predictions
    
    @staticmethod
    def log_event(event_type: str, user_id: int, details: str = ""):
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO logs (event_type, user_id, details)
            VALUES (?, ?, ?)
        ''', (event_type, user_id, details))
        conn.commit()
        conn.close()
    
    @staticmethod
    def get_stats():
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        
        stats = {}
        
        # Total users
        cursor.execute('SELECT COUNT(*) FROM users')
        stats['total_users'] = cursor.fetchone()[0]
        
        # Active users (with valid key)
        cursor.execute('SELECT COUNT(*) FROM users WHERE key_expiry > datetime("now")')
        stats['active_users'] = cursor.fetchone()[0]
        
        # Total predictions today
        cursor.execute('SELECT COUNT(*) FROM predictions WHERE date(timestamp) = date("now")')
        stats['today_predictions'] = cursor.fetchone()[0]
        
        # Total keys
        cursor.execute('SELECT COUNT(*) FROM keys')
        stats['total_keys'] = cursor.fetchone()[0]
        
        # Used keys
        cursor.execute('SELECT COUNT(*) FROM keys WHERE used_by IS NOT NULL')
        stats['used_keys'] = cursor.fetchone()[0]
        
        # Expired keys
        cursor.execute('SELECT COUNT(*) FROM keys WHERE expires_at < datetime("now")')
        stats['expired_keys'] = cursor.fetchone()[0]
        
        conn.close()
        return stats

# ===== BOT INITIALIZATION =====
logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(bot, storage=storage)

prediction_engine = PredictionEngine()
db = DatabaseManager()

# ===== HELPER FUNCTIONS =====
def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS

def check_maintenance(func):
    async def wrapper(message: types.Message, state: FSMContext = None, **kwargs):
        if MAINTENANCE_MODE and not is_admin(message.from_user.id):
            await message.answer("🚧 Bot is under maintenance. Please try again later.")
            return
        if state:
            await func(message, state, **kwargs)
        else:
            await func(message, **kwargs)
    return wrapper

def format_prediction_ui(game_mode: str, period: str, prediction: Dict) -> str:
    """Format prediction message with stylish UI"""
    confidence = prediction['confidence']
    confidence_bar = "█" * (confidence // 10) + "░" * (10 - confidence // 10)
    
    emoji_map = {
        "BIG": "🔴",
        "SMALL": "🔵",
        "number": "🎯"
    }
    
    prediction_display = f"{prediction['type']} ({prediction['number']})"
    
    message = f"""
🎯 BDG WINGO {'1 MIN' if game_mode == '1min' else '30 SEC'}
⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯
⏳ Period: {period}
🔮 Prediction: {prediction_display}
📊 Confidence: {confidence_bar} {confidence}%
💰 Cost: {PREDICTION_COST} coins

⏰ Next prediction in: 60s
    """
    
    return message.strip()

async def delete_old_messages(chat_id: int, message_id: int, delay: int = 30):
    """Delete message after delay"""
    await asyncio.sleep(delay)
    try:
        await bot.delete_message(chat_id, message_id)
    except:
        pass

# ===== COMMAND HANDLERS =====
@dp.message_handler(commands=['start'])
@check_maintenance
async def cmd_start(message: types.Message):
    user_id = message.from_user.id
    username = message.from_user.username
    full_name = message.from_user.full_name
    
    # Create user if not exists
    db.create_user(user_id, username, full_name)
    db.log_event("user_start", user_id)
    
    # Check if user has joined channel (if required)
    if CHANNEL_USERNAME:
        try:
            member = await bot.get_chat_member(CHANNEL_USERNAME, user_id)
            if member.status not in ['member', 'administrator', 'creator']:
                await message.answer(
                    f"📢 Please join our channel first: {CHANNEL_USERNAME}\n"
                    "Then use /start again."
                )
                return
        except:
            pass
    
    # Check if user has valid key
    user = db.get_user(user_id)
    if user:
        key_expiry = user[7]  # key_expiry column
        if key_expiry:
            expiry_date = datetime.strptime(key_expiry, '%Y-%m-%d %H:%M:%S')
            if expiry_date < datetime.now():
                await message.answer(
                    "🔑 Your key has expired!\n"
                    "Please login with a new key using /login <key>"
                )
                return
        
        if not user[2]:  # No UID set
            await message.answer(
                "👋 Welcome to BDG Wingo Predictor!\n\n"
                "📌 First, set your BDG UID:\n"
                "Use /setuid <your_bdg_uid>\n\n"
                "🔑 Then login with your key:\n"
                "Use /login <key>\n\n"
                "📊 After that, you can make predictions!"
            )
        elif not user[6]:  # No key used
            await message.answer(
                "👋 Welcome back!\n\n"
                "🔑 Please login with your key:\n"
                "Use /login <key>\n\n"
                "📊 After login, you can make predictions!"
            )
        else:
            await message.answer(
                "✅ Welcome back!\n\n"
                "🎯 Make predictions:\n"
                "• /predict_1min - 1 minute mode\n"
                "• /predict_30sec - 30 second mode\n\n"
                "📊 Check your balance: /balance\n"
                "📜 View history: /history\n"
                "🆔 Your UID: /myuid"
            )
    else:
        await message.answer("Error loading your profile. Please try again.")

@dp.message_handler(commands=['login'], state="*")
@check_maintenance
async def cmd_login(message: types.Message, state: FSMContext):
    args = message.get_args()
    if not args:
        await message.answer("Usage: /login <key>")
        return
    
    user_id = message.from_user.id
    result = db.use_key(args.strip(), user_id)
    
    if result is None:
        await message.answer("❌ Invalid or already used key!")
    elif result == "expired":
        await message.answer("❌ Key has expired!")
    elif result == "inactive":
        await message.answer("❌ Key is inactive!")
    else:
        coins_added = result['coins']
        expires_at = result['expires_at']
        
        expiry_date = datetime.strptime(expires_at, '%Y-%m-%d %H:%M:%S')
        days_left = (expiry_date - datetime.now()).days
        
        await message.answer(
            f"✅ Login successful!\n\n"
            f"💰 +{coins_added} coins added\n"
            f"📅 Key expires in: {days_left} days\n\n"
            f"🎯 Now you can make predictions:\n"
            f"• /predict_1min - 1 minute mode\n"
            f"• /predict_30sec - 30 second mode"
        )
        db.log_event("key_login", user_id, f"Key: {args[:10]}...")

@dp.message_handler(commands=['setuid'])
@check_maintenance
async def cmd_setuid(message: types.Message):
    args = message.get_args()
    if not args:
        await message.answer("Usage: /setuid <your_bdg_uid>")
        return
    
    user_id = message.from_user.id
    user = db.get_user(user_id)
    
    if user and user[2]:  # Already has UID
        await message.answer("❌ UID already set! Contact admin to reset.")
        return
    
    db.set_user_uid(user_id, args.strip())
    await message.answer(f"✅ BDG UID set to: {args.strip()}")
    db.log_event("uid_set", user_id, f"UID: {args.strip()}")

@dp.message_handler(commands=['myuid'])
@check_maintenance
async def cmd_myuid(message: types.Message):
    user_id = message.from_user.id
    user = db.get_user(user_id)
    
    if user and user[2]:
        await message.answer(f"📋 Your BDG UID: {user[2]}")
    else:
        await message.answer("❌ No UID set. Use /setuid <bdg_uid>")

@dp.message_handler(commands=['balance'])
@check_maintenance
async def cmd_balance(message: types.Message):
    user_id = message.from_user.id
    user = db.get_user(user_id)
    
    if user:
        coins = user[5]  # coins column
        key_expiry = user[7]
        
        if key_expiry:
            expiry_date = datetime.strptime(key_expiry, '%Y-%m-%d %H:%M:%S')
            days_left = max(0, (expiry_date - datetime.now()).days)
            expiry_text = f"⏳ Key expires in: {days_left} days"
        else:
            expiry_text = "🔑 No active key"
        
        await message.answer(
            f"💰 Your Balance: {coins} coins\n"
            f"{expiry_text}\n\n"
            f"🎯 Prediction cost: {PREDICTION_COST} coins"
        )

@dp.message_handler(commands=['predict_1min', 'predict_30sec'])
@check_maintenance
async def cmd_predict(message: types.Message):
    if not PREDICTION_ENABLED:
        await message.answer("❌ Predictions are temporarily disabled.")
        return
    
    user_id = message.from_user.id
    user = db.get_user(user_id)
    
    if not user:
        await message.answer("❌ User not found. Use /start first.")
        return
    
    # Check if user has UID
    if not user[2]:
        await message.answer("❌ Please set your BDG UID first: /setuid <bdg_uid>")
        return
    
    # Check if user has valid key
    if not user[6] or (user[7] and datetime.strptime(user[7], '%Y-%m-%d %H:%M:%S') < datetime.now()):
        await message.answer("❌ No valid key found. Use /login <key>")
        return
    
    # Check coins
    if user[5] < PREDICTION_COST:
        await message.answer("❌ Insufficient coins! Contact admin.")
        return
    
    # Check if banned
    if user[9]:  # is_banned column
        await message.answer("❌ You are banned from using the bot.")
        return
    
    # Determine game mode
    game_mode = "1min" if "1min" in message.text else "30sec"
    
    # Generate prediction
    period = prediction_engine.calculate_period(game_mode)
    prediction = prediction_engine.generate_prediction(game_mode, period)
    
    # Save prediction
    db.add_prediction(
        user_id, period, prediction['type'], 
        str(prediction['number']), game_mode, prediction['confidence']
    )
    
    # Format and send prediction
    prediction_msg = format_prediction_ui(game_mode, period, prediction)
    sent_msg = await message.answer(prediction_msg)
    
    # Auto delete old messages if enabled
    if AUTO_DELETE_OLD_MSGS:
        asyncio.create_task(delete_old_messages(message.chat.id, sent_msg.message_id, 65))
    
    db.log_event("prediction_made", user_id, f"{game_mode}: {prediction['type']}")

@dp.message_handler(commands=['history'])
@check_maintenance
async def cmd_history(message: types.Message):
    user_id = message.from_user.id
    user = db.get_user(user_id)
    
    if not user:
        await message.answer("❌ User not found.")
        return
    
    # Toggle history
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    new_state = not bool(user[10])  # history_enabled column
    cursor.execute('UPDATE users SET history_enabled = ? WHERE telegram_id = ?', (new_state, user_id))
    conn.commit()
    conn.close()
    
    status = "ENABLED ✅" if new_state else "DISABLED ❌"
    await message.answer(f"📜 Prediction history: {status}")
    
    # Show last predictions if enabled
    if new_state:
        predictions = db.get_user_predictions(user_id, 5)
        if predictions:
            history_text = "📜 Your Last Predictions:\n⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯\n"
            for pred in predictions:
                period, pred_type, value, mode, timestamp, result = pred
                history_text += f"⏰ {timestamp}\n🎯 {pred_type} ({value}) - {mode}\n"
                if result:
                    history_text += f"✅ Result: {result}\n"
                history_text += "⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯\n"
            await message.answer(history_text)

# ===== ADMIN COMMANDS =====
@dp.message_handler(commands=['panel'])
async def cmd_panel(message: types.Message):
    if not is_admin(message.from_user.id):
        await message.answer("❌ Admin only!")
        return
    
    keyboard = InlineKeyboardMarkup(row_width=2)
    buttons = [
        InlineKeyboardButton("📊 Stats", callback_data="admin_stats"),
        InlineKeyboardButton("👥 Users", callback_data="admin_users"),
        InlineKeyboardButton("🔑 Manage Keys", callback_data="admin_keys"),
        InlineKeyboardButton("💰 Manage Coins", callback_data="admin_coins"),
        InlineKeyboardButton("📢 Broadcast", callback_data="admin_broadcast"),
        InlineKeyboardButton("⚙️ Settings", callback_data="admin_settings")
    ]
    keyboard.add(*buttons)
    
    await message.answer("🛠 Admin Panel", reply_markup=keyboard)

@dp.message_handler(commands=['addkey'])
async def cmd_addkey(message: types.Message):
    if not is_admin(message.from_user.id):
        await message.answer("❌ Admin only!")
        return
    
    await message.answer(
        "🔑 Create New Key\n\n"
        "Send in format:\n"
        "<key> <coins> <expiry_days>\n\n"
        "Example:\n"
        "ABC123 100 30"
    )
    await UserStates.waiting_for_key_creation.set()

@dp.message_handler(state=UserStates.waiting_for_key_creation)
async def process_key_creation(message: types.Message, state: FSMContext):
    try:
        parts = message.text.split()
        if len(parts) != 3:
            await message.answer("❌ Invalid format! Use: <key> <coins> <expiry_days>")
            await state.finish()
            return
        
        key_text, coins_str, days_str = parts
        coins = int(coins_str)
        days = int(days_str)
        
        expiry_date = datetime.now() + timedelta(days=days)
        expiry_str = expiry_date.strftime('%Y-%m-%d %H:%M:%S')
        
        success = db.create_key(key_text, coins, expiry_str, message.from_user.id)
        
        if success:
            await message.answer(
                f"✅ Key created successfully!\n\n"
                f"🔑 Key: {key_text}\n"
                f"💰 Coins: {coins}\n"
                f"📅 Expires: {expiry_str}"
            )
            db.log_event("key_created", message.from_user.id, f"Key: {key_text}")
        else:
            await message.answer("❌ Key already exists!")
        
    except ValueError:
        await message.answer("❌ Invalid numbers!")
    finally:
        await state.finish()

@dp.message_handler(commands=['showkeys'])
async def cmd_showkeys(message: types.Message):
    if not is_admin(message.from_user.id):
        await message.answer("❌ Admin only!")
        return
    
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('''
        SELECT key_text, coins, expires_at, used_by, is_active
        FROM keys ORDER BY created_at DESC LIMIT 10
    ''')
    keys = cursor.fetchall()
    conn.close()
    
    if not keys:
        await message.answer("📭 No keys found.")
        return
    
    response = "🔑 Last 10 Keys:\n⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯\n"
    for key in keys:
        key_text, coins, expires_at, used_by, is_active = key
        status = "✅ Active" if is_active else "❌ Inactive"
        used = "✅ Used" if used_by else "🆓 Available"
        response += f"🔑 {key_text}\n💰 {coins} coins\n📅 {expires_at}\n{status} | {used}\n⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯\n"
    
    await message.answer(response)

@dp.message_handler(commands=['addcoins'])
async def cmd_addcoins(message: types.Message):
    if not is_admin(message.from_user.id):
        await message.answer("❌ Admin only!")
        return
    
    await message.answer(
        "💰 Add Coins\n\n"
        "Send in format:\n"
        "<telegram_id> <amount>\n\n"
        "Example:\n"
        "123456789 100"
    )
    await UserStates.waiting_for_coins_addition.set()

@dp.message_handler(state=UserStates.waiting_for_coins_addition)
async def process_add_coins(message: types.Message, state: FSMContext):
    try:
        parts = message.text.split()
        if len(parts) != 2:
            await message.answer("❌ Invalid format! Use: <telegram_id> <amount>")
            await state.finish()
            return
        
        target_id = int(parts[0])
        amount = int(parts[1])
        
        db.update_user_coins(target_id, amount)
        
        await message.answer(f"✅ Added {amount} coins to user {target_id}")
        db.log_event("coins_added", message.from_user.id, f"To: {target_id}, Amount: {amount}")
        
    except ValueError:
        await message.answer("❌ Invalid numbers!")
    finally:
        await state.finish()

@dp.message_handler(commands=['broadcast'])
async def cmd_broadcast(message: types.Message):
    if not is_admin(message.from_user.id):
        await message.answer("❌ Admin only!")
        return
    
    await message.answer(
        "📢 Send broadcast message:\n\n"
        "Type your message to send to all users."
    )
    await UserStates.waiting_for_broadcast.set()

@dp.message_handler(state=UserStates.waiting_for_broadcast)
async def process_broadcast(message: types.Message, state: FSMContext):
    broadcast_msg = message.text
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT telegram_id FROM users WHERE is_banned = 0')
    users = cursor.fetchall()
    conn.close()
    
    sent = 0
    failed = 0
    
    for user in users:
        try:
            await bot.send_message(user[0], f"📢 Broadcast:\n\n{broadcast_msg}")
            sent += 1
        except (BotBlocked, ChatNotFound):
            failed += 1
        await asyncio.sleep(0.05)  # Rate limiting
    
    await message.answer(
        f"📊 Broadcast completed!\n"
        f"✅ Sent: {sent}\n"
        f"❌ Failed: {failed}"
    )
    await state.finish()

@dp.message_handler(commands=['stats'])
async def cmd_stats(message: types.Message):
    if not is_admin(message.from_user.id):
        await message.answer("❌ Admin only!")
        return
    
    stats = db.get_stats()
    
    response = f"""
📊 BOT STATISTICS
⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯
👥 Total Users: {stats['total_users']}
✅ Active Users: {stats['active_users']}
🎯 Today's Predictions: {stats['today_predictions']}
🔑 Total Keys: {stats['total_keys']}
✅ Used Keys: {stats['used_keys']}
❌ Expired Keys: {stats['expired_keys']}
⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯
💰 Prediction Cost: {PREDICTION_COST} coins
🔧 Maintenance: {'ON 🔴' if MAINTENANCE_MODE else 'OFF 🟢'}
🎯 Predictions: {'ENABLED 🟢' if PREDICTION_ENABLED else 'DISABLED 🔴'}
    """
    
    await message.answer(response.strip())

@dp.message_handler(commands=['users'])
async def cmd_users(message: types.Message):
    if not is_admin(message.from_user.id):
        await message.answer("❌ Admin only!")
        return
    
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('''
        SELECT telegram_id, username, coins, bdg_uid, key_expiry, is_banned
        FROM users ORDER BY last_active DESC LIMIT 20
    ''')
    users = cursor.fetchall()
    conn.close()
    
    response = "👥 Last 20 Active Users:\n⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯\n"
    for user in users:
        user_id, username, coins, bdg_uid, key_expiry, is_banned = user
        username = username or "No username"
        status = "🔴 BANNED" if is_banned else "🟢 Active"
        response += f"👤 {username} (ID: {user_id})\n💰 {coins} coins\n🆔 {bdg_uid or 'No UID'}\n{status}\n⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯\n"
    
    await message.answer(response)

# ===== CALLBACK QUERIES =====
@dp.callback_query_handler(lambda c: c.data.startswith('admin_'))
async def process_admin_callback(callback_query: types.CallbackQuery):
    user_id = callback_query.from_user.id
    if not is_admin(user_id):
        await callback_query.answer("❌ Admin only!")
        return
    
    action = callback_query.data
    
    if action == "admin_stats":
        stats = db.get_stats()
        response = f"""
📊 BOT STATISTICS
⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯
👥 Total Users: {stats['total_users']}
✅ Active Users: {stats['active_users']}
🎯 Today's Predictions: {stats['today_predictions']}
🔑 Total Keys: {stats['total_keys']}
        """
        await callback_query.message.answer(response.strip())
    
    elif action == "admin_users":
        await cmd_users(callback_query.message)
    
    elif action == "admin_keys":
        await cmd_showkeys(callback_query.message)
    
    elif action == "admin_broadcast":
        await callback_query.message.answer(
            "📢 Use /broadcast command to send a message to all users."
        )
    
    await callback_query.answer()

# ===== SYSTEM COMMANDS =====
@dp.message_handler(commands=['ping'])
async def cmd_ping(message: types.Message):
    start_time = time.time()
    msg = await message.answer("🏓 Pong!")
    end_time = time.time()
    latency = round((end_time - start_time) * 1000, 2)
    
    await msg.edit_text(f"🏓 Pong! Latency: {latency}ms")

@dp.message_handler(commands=['uptime'])
async def cmd_uptime(message: types.Message):
    # This would track bot start time
    await message.answer("⏰ Bot is running...")

# ===== ERROR HANDLER =====
@dp.errors_handler()
async def errors_handler(update: types.Update, exception: Exception):
    logging.error(f"Update {update} caused error {exception}")
    return True

# ===== MAIN FUNCTION =====
async def on_startup(dp):
    init_database()
    logging.info("Bot started!")
    
    # Notify admins
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, "🤖 BDG Wingo Bot started successfully!")
        except:
            pass

async def on_shutdown(dp):
    logging.info("Bot shutting down...")
    # Cleanup if needed

if __name__ == '__main__':
    # Initialize database
    init_database()
    
    # Start the bot
    executor.start_polling(dp, skip_updates=True, 
                          on_startup=on_startup, 
                          on_shutdown=on_shutdown)