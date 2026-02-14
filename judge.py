import asyncio
import logging
import argparse

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram import types
from aiogram.utils.keyboard import InlineKeyboardBuilder

from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage

import subprocess
import os
import shutil

import json
import html

workdir = "tmp_code"


def get_user_workdir(user_id: int) -> str:
    return os.path.join(workdir, str(user_id))


def cleanup_user_workdir(user_id: int):
    user_dir = get_user_workdir(user_id)
    if os.path.exists(user_dir):
        shutil.rmtree(user_dir)


class CompileCode(StatesGroup):
    wait_code = State()
    wait_input = State()


class WaitToken(StatesGroup):
    wait_token = State()


def get_tokens_dict():
    with open("tokens.json", "r", encoding="utf-8") as f:
        tokens = json.load(f)
    return tokens


def change_tokens_dict(tokens):
    with open("tokens.json", "w", encoding="utf-8") as f:
        json.dump(tokens, f, ensure_ascii=False, indent=2)


async def get_cpp_file(message: types.Message, state: FSMContext):
    await message.answer("Пришлите файл с кодом C++ (расширение .cpp).")
    await state.clear()
    await state.set_state(CompileCode.wait_code)


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--token", required=True, help="Telegram bot token from BotFather"
    )
    return parser.parse_args()


async def main(token: str) -> None:

    bot = Bot(
        token=token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    dp = Dispatcher(storage=MemoryStorage())

    @dp.message(CommandStart())
    async def token_start(message: types.Message, state: FSMContext) -> None:
        await state.set_state(WaitToken.wait_token)
        await message.answer(
            "Здравствуйте! Этот бот позволяет компилировать и запускать C++ код.\nВремя выполнения ограничено 2 секунды.\nПожалуйста, отправьте ваш токен для входа."
        )

    @dp.message(WaitToken.wait_token)
    async def answer_to_token(message: types.Message, state: FSMContext):
        tokens = get_tokens_dict()

        token = message.text
        owner = tokens.get(token)

        user_id = message.from_user.id

        if token not in tokens:
            await message.answer("Данного токена не существует.\nПопробуйте другой.")

        elif owner is None and user_id not in tokens.values():
            tokens[token] = user_id
            await get_cpp_file(message, state)
            change_tokens_dict(tokens)

        elif owner == user_id:
            cleanup_user_workdir(user_id)

            await get_cpp_file(message, state)

        else:
            await message.answer("Данный токен не принадлежит вам,\nпопробуйте другой.")
            return

    @dp.callback_query(F.data == "start")
    async def start_cb(callback: types.CallbackQuery, state: FSMContext):
        cleanup_user_workdir(callback.from_user.id)
        await get_cpp_file(callback.message, state)
        await callback.answer()

    @dp.message(CompileCode.wait_code)
    async def compile(message: types.Message, state: FSMContext):
        builder = InlineKeyboardBuilder()
        builder.add(
            types.InlineKeyboardButton(text="Вернуться.", callback_data="start")
        )
        doc = message.document

        if not doc or not doc.file_name.endswith(".cpp"):
            await message.answer(
                "Файл должен иметь расширение .cpp.\nПожалуйста, пришлите корректный файл."
            )
            return

        file = await bot.get_file(doc.file_id)
        user_id = message.from_user.id

        os.makedirs(workdir, exist_ok=True)
        tmpdir = get_user_workdir(user_id)
        os.makedirs(tmpdir, exist_ok=True)
        cpp_path = os.path.join(tmpdir, "main.cpp")

        await bot.download_file(file.file_path, cpp_path)

        exe_path = os.path.join(tmpdir, "main")

        compile_proc = subprocess.run(
            ["g++", cpp_path, "-std=c++17", "-O2", "-o", exe_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        if compile_proc.returncode != 0:
            await message.answer(
                f"Ошибка компиляции:\n<pre>{html.escape(compile_proc.stderr)}</pre>\nПожалуйста, пришлите новый файл с кодом C++ или вернитесь на главную страницу.",
                reply_markup=builder.as_markup(),
            )
            return

        await message.answer("Файл принят. Теперь отправьте входные данные.")

        await state.set_state(CompileCode.wait_input)

    @dp.message(CompileCode.wait_input, F.text)
    async def run_code(message: types.Message, state: FSMContext):
        builder = InlineKeyboardBuilder()
        builder.add(
            types.InlineKeyboardButton(text="Вернуться.", callback_data="start")
        )

        input_data = message.text
        user_id = message.from_user.id
        tmpdir = get_user_workdir(user_id)
        exe_path = os.path.join(tmpdir, "main")

        try:
            run_proc = subprocess.run(
                [exe_path],
                input=input_data,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=2,
            )
        except subprocess.TimeoutExpired:
            await message.answer(
                "Превышено время выполнения (2 секунды)\nМожете вернуться на главную страницу.",
                reply_markup=builder.as_markup(),
            )
            return

        if run_proc.stderr:
            await message.answer(
                f"Ошибка выполнения:\n<pre>{html.escape(run_proc.stderr)}</pre>\nМожете вернуться на главную страницу.",
                reply_markup=builder.as_markup(),
            )

        await message.answer(
            f"Вывод программы:\n<pre>{html.escape(run_proc.stdout)}</pre>\nВы можете прислать новые входные данные или вернуться на главную страницу.",
            reply_markup=builder.as_markup(),
        )

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    args = parse_args()
    asyncio.run(main(args.token))
