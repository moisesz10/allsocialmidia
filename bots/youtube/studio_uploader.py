import argparse
import csv
import logging
import os
import time
from datetime import datetime, timedelta
from typing import List, Tuple

from playwright.sync_api import sync_playwright

logger = logging.getLogger(__name__)


def load_youtube_csv(csv_path: str, video_filter: str) -> List[dict]:
    """Lê e valida o CSV de agendamento do YouTube filtrando por tipo ('short' ou 'long')."""
    if not os.path.exists(csv_path):
        raise FileNotFoundError(f"Arquivo CSV não encontrado: {csv_path}")

    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = [row for row in reader if video_filter in row.get("video_id", "")]

    return rows


def upload_video(
    page,
    video_path: str,
    title: str,
    description: str,
    schedule_date: str,
    schedule_time: str,
    publish_now: bool = False,
) -> bool:
    """Executa o fluxo de upload e agendamento no YouTube Studio via Playwright."""
    if not os.path.exists(video_path):
        logger.error("Arquivo de vídeo não encontrado: %s", video_path)
        return False

    logger.info("Iniciando upload de: %s", title)

    page.goto("https://studio.youtube.com/", wait_until="load", timeout=60000)
    time.sleep(3)

    current_url = page.url
    if "/channel/" in current_url:
        channel_id = current_url.split("/channel/")[1].split("/")[0]
        upload_url = f"https://studio.youtube.com/channel/{channel_id}/videos/upload?d=ud"
        page.goto(upload_url, wait_until="load", timeout=60000)
    else:
        page.locator("ytcp-button#create-icon").click()
        time.sleep(1)
        page.locator("tp-yt-paper-item#text-item-0").click()

    time.sleep(3)

    try:
        page.locator("input[type=file]").set_input_files(video_path, timeout=20000)
    except Exception as err:
        logger.error("Erro ao selecionar arquivo %s: %s", video_path, err)
        return False

    time.sleep(10)

    try:
        title_box = page.locator("div#textbox").first
        title_box.click(force=True, timeout=10000)
        time.sleep(0.5)
        page.keyboard.press("Control+A")
        page.keyboard.press("Delete")
        page.keyboard.type(title, delay=30)
        time.sleep(0.5)
        page.evaluate(
            """() => {
            const b = document.querySelectorAll('div#textbox')[0];
            if (b) b.dispatchEvent(new InputEvent('input', {bubbles:true}));
        }"""
        )
    except Exception as err:
        logger.warning("Erro ao preencher título: %s", err)

    try:
        desc_box = page.locator("div#textbox").nth(1)
        desc_box.click(force=True, timeout=10000)
        time.sleep(0.5)
        page.keyboard.press("Control+A")
        page.keyboard.press("Delete")
        page.keyboard.type(description, delay=10)
        time.sleep(0.5)
        page.evaluate(
            """() => {
            const b = document.querySelectorAll('div#textbox')[1];
            if (b) b.dispatchEvent(new InputEvent('input', {bubbles:true}));
        }"""
        )
    except Exception as err:
        logger.warning("Erro ao preencher descrição: %s", err)

    try:
        page.locator("tp-yt-paper-radio-button[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']").click(force=True, timeout=5000)
        time.sleep(1)
    except Exception as err:
        logger.warning("Erro ao marcar NOT FOR KIDS: %s", err)

    for _ in range(10):
        try:
            sched = page.locator("tp-yt-paper-radio-button[name='SCHEDULE']")
            if sched.is_visible(timeout=1000):
                break
        except Exception:
            pass

        try:
            next_btn = page.locator("ytcp-button#next-button")
            if next_btn.is_visible(timeout=1000) and next_btn.is_enabled(timeout=1000):
                next_btn.click(force=True)
                time.sleep(3)
        except Exception:
            pass

    if publish_now:
        try:
            page.locator("tp-yt-paper-radio-button[name='PUBLIC']").click()
            time.sleep(1)
        except Exception as err:
            logger.warning("Erro ao selecionar PUBLIC: %s", err)
    else:
        try:
            page.locator("tp-yt-paper-radio-button[name='SCHEDULE']").click()
            time.sleep(1)

            datepicker = page.locator("ytcp-text-dropdown-trigger#datepicker-trigger")
            datepicker.click()
            page.keyboard.press("Control+A")
            page.keyboard.insert_text(schedule_date)
            page.keyboard.press("Enter")
            time.sleep(1)

            timepicker = page.locator("ytcp-text-dropdown-trigger#time-of-day-trigger")
            timepicker.click()
            page.keyboard.press("Control+A")
            page.keyboard.insert_text(schedule_time)
            page.keyboard.press("Enter")
            time.sleep(1)
        except Exception as err:
            logger.warning("Erro ao agendar: %s", err)

    try:
        page.click("ytcp-button#done-button")
        time.sleep(5)
        page.click("ytcp-button#close-button")
        logger.info("Vídeo agendado com sucesso: %s", title)
        return True
    except Exception as err:
        logger.error("Erro ao concluir agendamento: %s", err)
        return False


def run_youtube_batch(
    csv_path: str,
    video_filter: str,
    schedule_time: str = "19:00",
    dry_run: bool = False,
) -> Tuple[int, int]:
    """Executa o lote de uploads no YouTube Studio. Retorna (sucessos, falhas)."""
    videos = load_youtube_csv(csv_path, video_filter=video_filter)
    if not videos:
        logger.info("Nenhum vídeo '%s' encontrado no CSV: %s", video_filter, csv_path)
        return 0, 0

    if dry_run:
        logger.info("Modo DRY-RUN ativo: %d vídeos '%s' validados.", len(videos), video_filter)
        return len(videos), 0

    current_day = datetime.now()
    success_count = 0
    fail_count = 0

    with sync_playwright() as p:
        try:
            browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
            context = browser.contexts[0]
            page = next((pg for pg in context.pages if "studio.youtube.com" in pg.url), None)
            if not page:
                page = context.new_page()
        except Exception as err:
            logger.error("Erro ao conectar na porta 9222: %s", err)
            return 0, len(videos)

        page.on("dialog", lambda d: d.accept())

        try:
            for i, vid in enumerate(videos):
                is_first_day = i == 0
                date_str = current_day.strftime("%d/%m/%Y")
                desc = f"{vid.get('legenda_post', '')}\n\n{vid.get('hashtags', '')}".strip()
                video_path = os.path.abspath(vid["caminho_arquivo_video"])

                ok = upload_video(
                    page=page,
                    video_path=video_path,
                    title=vid["titulo"],
                    description=desc,
                    schedule_date=date_str,
                    schedule_time=schedule_time,
                    publish_now=is_first_day,
                )
                if ok:
                    success_count += 1
                else:
                    fail_count += 1
                time.sleep(5)
                current_day += timedelta(days=1)
        finally:
            page.close()

    return success_count, fail_count


def parse_uploader_args(default_csv: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("csv_path", nargs="?", default=default_csv)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()
