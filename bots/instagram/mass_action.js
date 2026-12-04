const puppeteer = require('puppeteer-core');
const { sleep, log, parseFlags, requireExplicitConfirmation } = require('../shared/bot_utils');

// ==========================================
// CONFIGURAÇÕES CONSERVADORAS DE SEGURANÇA E RATE LIMITS
// ==========================================
const DELAY_BETWEEN_DELETES_MS = 20000;
const DELAY_BETWEEN_FOLLOWS_MIN_MS = 15000;
const DELAY_BETWEEN_FOLLOWS_MAX_MS = 30000;
const MAX_FOLLOWS_PER_RUN = 20;
const MAX_DELETES_PER_RUN = 25;

const randomSleep = async (min, max) => {
    const time = Math.floor(Math.random() * (max - min + 1) + min);
    log('INFO', `Aguardando ${Math.round(time / 1000)}s por segurança (rate limit).`);
    await sleep(time);
};

async function runMassAction() {
    const flags = parseFlags(process.argv);
    const action = flags.positional[0]; // 'delete' ou 'follow'
    const targetUsername = flags.positional[1];

    if (!action || (action !== 'delete' && action !== 'follow')) {
        console.log('Uso: node bots/instagram/mass_action.js <delete|follow> [targetUsername] [--confirm] [--dry-run]');
        console.log('Ex:  node bots/instagram/mass_action.js delete --dry-run');
        console.log('Ex:  node bots/instagram/mass_action.js follow usuario_alvo --confirm');
        return;
    }

    if (action === 'follow' && !targetUsername) {
        log('ERROR', 'Informe o username alvo para a ação follow.');
        process.exitCode = 1;
        return;
    }

    if (flags.dryRun) {
        log('INFO', 'Modo DRY-RUN ativo: nenhuma ação real será executada.', {
            action,
            targetUsername: targetUsername || null,
            maxDeletes: MAX_DELETES_PER_RUN,
            maxFollows: MAX_FOLLOWS_PER_RUN,
        });
        return;
    }

    const confirmed = await requireExplicitConfirmation(
        `instagram:${action}${targetUsername ? ':' + targetUsername : ''}`,
        flags.confirm
    );
    if (!confirmed) {
        log('WARN', 'Operação sensível cancelada por falta de confirmação explícita.');
        return;
    }

    log('INFO', `Iniciando Bot Mass Action (${action})...`);

    const browser = await puppeteer.connect({
        browserURL: 'http://127.0.0.1:9222',
        defaultViewport: null,
    });

    try {
        const pages = await browser.pages();
        let page = pages.find((p) => p.url().includes('instagram.com'));

        if (!page) {
            page = await browser.newPage();
        } else {
            await page.bringToFront();
        }

        await page.goto('https://www.instagram.com/', { waitUntil: 'domcontentloaded', timeout: 60000 });
        await sleep(5000);

        if (action === 'delete') {
            await deletePosts(page);
        } else if (action === 'follow') {
            await followUsers(page, targetUsername);
        }
    } catch (e) {
        log('ERROR', 'Erro inesperado no mass_action', { error: e.message });
    } finally {
        await browser.disconnect();
        log('INFO', 'Desconectado do navegador.');
    }
}

async function deletePosts(page) {
    log('INFO', 'Acessando o próprio perfil para deletar posts (limite seguro)...', { max: MAX_DELETES_PER_RUN });

    const profileLink = await page.$(
        'a[href^="/"][href$="/"]:not([href="/"]):not([href="/explore/"]):not([href="/reels/"])'
    );
    if (!profileLink) {
        log('ERROR', 'Não foi possível encontrar o link do perfil. Certifique-se de estar logado.');
        return;
    }
    await profileLink.click();
    await sleep(5000);

    let deletedCount = 0;
    while (deletedCount < MAX_DELETES_PER_RUN) {
        const firstPost = await page.$('article a[href^="/p/"], article a[href^="/reel/"]');
        if (!firstPost) {
            log('INFO', 'Nenhum post encontrado.');
            break;
        }

        await firstPost.click();
        await sleep(3000);

        try {
            const optionsBtn = await page.$('svg[aria-label="More options"], svg[aria-label="Mais opções"]');
            if (!optionsBtn) {
                log('WARN', 'Botão de opções não encontrado.');
                break;
            }
            const clickableParent = await optionsBtn.evaluateHandle((el) => el.closest('button, [role="button"]'));
            await clickableParent.click();
            await sleep(2000);

            const deleteOptions = await page.$$('div[role="dialog"] button, div[role="button"]');
            let clickedDelete = false;
            for (const btn of deleteOptions) {
                const text = await page.evaluate((el) => el.textContent.toLowerCase(), btn);
                if (text === 'delete' || text === 'excluir') {
                    await btn.click();
                    clickedDelete = true;
                    break;
                }
            }
            if (!clickedDelete) {
                log('WARN', 'Opção de deletar não encontrada.');
                break;
            }
            await sleep(2000);

            const confirmBtns = await page.$$('div[role="dialog"] button');
            for (const btn of confirmBtns) {
                const text = await page.evaluate((el) => el.textContent.toLowerCase(), btn);
                if (text === 'delete' || text === 'excluir') {
                    await btn.click();
                    break;
                }
            }

            deletedCount++;
            log('INFO', 'Post deletado.', { deletedCount });
            await sleep(DELAY_BETWEEN_DELETES_MS);
            await page.reload({ waitUntil: 'domcontentloaded' });
            await sleep(5000);
        } catch (err) {
            log('ERROR', 'Erro ao deletar post', { error: err.message });
            break;
        }
    }
}

async function followUsers(page, targetUsername) {
    log('INFO', 'Iniciando follow conservador', { targetUsername, maxFollows: MAX_FOLLOWS_PER_RUN });
    await page.goto(`https://www.instagram.com/${encodeURIComponent(targetUsername)}/`, {
        waitUntil: 'domcontentloaded',
        timeout: 60000,
    });
    await sleep(4000);

    const followersLink = await page.$(`a[href="/${targetUsername}/followers/"]`);
    if (!followersLink) {
        log('ERROR', 'Link de seguidores não encontrado.');
        return;
    }
    await followersLink.click();
    await sleep(4000);

    let followedCount = 0;
    while (followedCount < MAX_FOLLOWS_PER_RUN) {
        const buttons = await page.$$('div[role="dialog"] button');
        let acted = false;
        for (const btn of buttons) {
            if (followedCount >= MAX_FOLLOWS_PER_RUN) break;
            const text = await page.evaluate((el) => el.textContent.trim().toLowerCase(), btn);
            if (text === 'follow' || text === 'seguir') {
                await btn.click();
                followedCount++;
                acted = true;
                log('INFO', 'Usuário seguido.', { followedCount });
                await randomSleep(DELAY_BETWEEN_FOLLOWS_MIN_MS, DELAY_BETWEEN_FOLLOWS_MAX_MS);
            }
        }
        if (!acted) break;
    }
}

if (require.main === module) {
    runMassAction();
}

module.exports = {
    MAX_FOLLOWS_PER_RUN,
    MAX_DELETES_PER_RUN,
    DELAY_BETWEEN_FOLLOWS_MIN_MS,
    DELAY_BETWEEN_FOLLOWS_MAX_MS,
};
