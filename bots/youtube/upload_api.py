import argparse
import os
import time

from playwright.sync_api import sync_playwright


def upload_images(profile_pic_path: str, banner_pic_path: str, dry_run: bool = False):
    if not os.path.exists(profile_pic_path):
        raise FileNotFoundError(f"Imagem de perfil não encontrada: {profile_pic_path}")
    if not os.path.exists(banner_pic_path):
        raise FileNotFoundError(f"Imagem de banner não encontrada: {banner_pic_path}")

    if dry_run:
        print(f"DRY-RUN: Imagens validadas ({profile_pic_path}, {banner_pic_path}).")
        return

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://localhost:9222")
        context = browser.contexts[0]
        page = next(
            (pg for pg in context.pages if "editing/profile" in pg.url or "studio.youtube.com/channel" in pg.url),
            None,
        )
        if not page:
            print("Could not find the YouTube Studio page.")
            return

        with page.expect_file_chooser() as fc_info:
            page.locator("span:has-text('Foto')").locator("xpath=../..").locator(
                "button:has-text('Enviar')"
            ).first.click()
        fc_info.value.set_files(profile_pic_path)
        time.sleep(1)
        page.locator("button:has-text('Pronto')").first.click()
        time.sleep(2)

        with page.expect_file_chooser() as fc_info:
            page.locator("span:has-text('Imagem do banner')").locator("xpath=../..").locator(
                "button:has-text('Enviar')"
            ).first.click()
        fc_info.value.set_files(banner_pic_path)
        time.sleep(1)
        page.locator("button:has-text('Pronto')").first.click()
        time.sleep(2)

        page.locator("button:has-text('Publicar')").first.click()
        time.sleep(3)
        print("Upload completed successfully!")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Upload de imagens de perfil e banner no YouTube Studio")
    parser.add_argument("--profile-pic", required=True, help="Caminho da imagem de perfil")
    parser.add_argument("--banner-pic", required=True, help="Caminho da imagem de banner")
    parser.add_argument("--dry-run", action="store_true", help="Valida arquivos sem abrir navegador")
    args = parser.parse_args()
    upload_images(args.profile_pic, args.banner_pic, dry_run=args.dry_run)
