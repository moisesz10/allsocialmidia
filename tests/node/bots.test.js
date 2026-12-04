const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const {
    parseFlags,
    loadAndValidateCsv,
    requireExplicitConfirmation,
} = require('../../bots/shared/bot_utils');
const massAction = require('../../bots/instagram/mass_action');

test('parseFlags parses --dry-run, --confirm and positional args', () => {
    const flags = parseFlags(['node', 'script.js', 'delete', 'user1', '--dry-run', '--confirm']);
    assert.equal(flags.dryRun, true);
    assert.equal(flags.confirm, true);
    assert.deepEqual(flags.positional, ['delete', 'user1']);
});

test('loadAndValidateCsv validates columns and media files', () => {
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'asm-test-'));
    const mediaFile = path.join(tmpDir, 'video.mp4');
    fs.writeFileSync(mediaFile, 'FAKE');

    const csvFile = path.join(tmpDir, 'schedule.csv');
    fs.writeFileSync(
        csvFile,
        `tipo,data,hora,texto,caminho_midia\nreel,01/01/2027,18:00,Teste,${mediaFile}\n`
    );

    const records = loadAndValidateCsv(csvFile, ['tipo', 'data', 'hora', 'texto', 'caminho_midia'], true);
    assert.equal(records.length, 1);
    assert.equal(records[0].tipo, 'reel');

    assert.throws(() => {
        loadAndValidateCsv(csvFile, ['missing_col'], false);
    }, /Coluna obrigatória ausente/);

    fs.rmSync(tmpDir, { recursive: true, force: true });
});

test('requireExplicitConfirmation blocks when confirmFlag is false in non-TTY', async () => {
    delete process.env.CONFIRM_SENSITIVE_ACTION;
    const allowed = await requireExplicitConfirmation('instagram:delete', false);
    assert.equal(allowed, false);

    const allowedWithFlag = await requireExplicitConfirmation('instagram:delete', true);
    assert.equal(allowedWithFlag, true);
});

test('mass_action enforces conservative rate limits', () => {
    assert.ok(massAction.MAX_FOLLOWS_PER_RUN <= 50, 'MAX_FOLLOWS_PER_RUN must be conservative');
    assert.ok(massAction.DELAY_BETWEEN_FOLLOWS_MIN_MS >= 10000, 'Follow delay must be >= 10s');
});
