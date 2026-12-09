import sqlite3
from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
  age INTEGER, sex TEXT, height_cm REAL, weight REAL,
  goal TEXT, kcal_target INTEGER, water_target INTEGER, steps_target INTEGER,
  workout_days INTEGER, reminder TEXT, goal_weight REAL, goal_start REAL,
  phone_steps_since TEXT, participant TEXT);
CREATE TABLE IF NOT EXISTS days(
  user_id INTEGER NOT NULL REFERENCES users(id), date TEXT NOT NULL,
  weight REAL, steps INTEGER, food_done INTEGER NOT NULL DEFAULT 0,
  steps_auto INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(user_id, date));
CREATE TABLE IF NOT EXISTS foods_log(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), date TEXT NOT NULL,
  name TEXT, amount REAL, unit TEXT, kcal REAL, protein REAL, fat REAL, carbs REAL,
  sugar REAL, fiber REAL);
CREATE TABLE IF NOT EXISTS custom_foods(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  name TEXT NOT NULL, kcal REAL NOT NULL, unit TEXT NOT NULL,
  protein REAL, carbs REAL, fat REAL);
CREATE TABLE IF NOT EXISTS food_prefs(
  user_id INTEGER NOT NULL REFERENCES users(id), name TEXT NOT NULL, pref TEXT NOT NULL,
  PRIMARY KEY(user_id, name));
CREATE TABLE IF NOT EXISTS water_log(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), date TEXT NOT NULL,
  ml INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS exercise_log(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), date TEXT NOT NULL,
  name TEXT NOT NULL, amount REAL NOT NULL, unit TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS routines(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS routine_items(
  id INTEGER PRIMARY KEY, routine_id INTEGER NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
  name TEXT NOT NULL, sets INTEGER, reps INTEGER, load REAL, minutes REAL, intensity TEXT);
CREATE TABLE IF NOT EXISTS meals(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meal_items(
  id INTEGER PRIMARY KEY, meal_id INTEGER NOT NULL REFERENCES meals(id) ON DELETE CASCADE,
  name TEXT, amount REAL, unit TEXT, kcal REAL, protein REAL, fat REAL, carbs REAL,
  sugar REAL, fiber REAL);
CREATE TABLE IF NOT EXISTS predictions(
  user_id INTEGER NOT NULL REFERENCES users(id), made_on TEXT NOT NULL,
  baseline REAL NOT NULL, predicted REAL NOT NULL, method TEXT NOT NULL,
  PRIMARY KEY(user_id, made_on));
"""


def get():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close(_=None):
    con = g.pop("db", None)
    if con is not None:
        con.close()


def init():
    con = get()
    con.executescript(SCHEMA)
    # ترقية قاعدة بيانات من نسخة أقدم
    for table, column, kind in (
            ("users", "goal_weight", "REAL"), ("users", "goal_start", "REAL"),
            ("users", "phone_steps_since", "TEXT"), ("users", "participant", "TEXT"),
            ("users", "day_start", "INTEGER NOT NULL DEFAULT 0"), ("users", "day_current", "TEXT"),
            ("days", "steps_auto", "INTEGER NOT NULL DEFAULT 0"),
            ("foods_log", "sugar", "REAL"), ("foods_log", "fiber", "REAL"),
            ("foods_log", "meal", "TEXT"),
            ("meal_items", "sugar", "REAL"), ("meal_items", "fiber", "REAL"),
            ("custom_foods", "protein", "REAL"), ("custom_foods", "carbs", "REAL"),
            ("custom_foods", "fat", "REAL"),
            ("exercise_log", "sets", "INTEGER"), ("exercise_log", "reps", "INTEGER"),
            ("exercise_log", "load", "REAL"), ("exercise_log", "kcal", "REAL"),
            ("exercise_log", "minutes", "REAL"), ("exercise_log", "intensity", "TEXT")):
        if column not in {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
    con.commit()
