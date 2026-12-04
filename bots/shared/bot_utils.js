const fs = require('fs');
const readline = require('readline');
const { parse } = require('csv-parse/sync');

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function log(level, message, meta = {}) {
    const entry = {
        timestamp: new Date().toISOString(),
        level,
        message,
        ...meta,
    };
    console.log(JSON.stringify(entry));
}

function parseFlags(argv) {
    const args = argv.slice(2);
    const flags = {
        dryRun: args.includes('--dry-run'),
        confirm: args.includes('--confirm'),
        positional: args.filter((a) => !a.startsWith('--')),
    };
    return flags;
}

function loadAndValidateCsv(csvPath, requiredColumns = [], verifyMediaExists = true) {
    if (!fs.existsSync(csvPath)) {
        throw new Error(`Arquivo CSV não encontrado: ${csvPath}`);
    }

    const csvData = fs.readFileSync(csvPath, 'utf8');
    const records = parse(csvData, {
        columns: true,
        skip_empty_lines: true,
    });

    if (!Array.isArray(records) || records.length === 0) {
        return [];
    }

    for (const col of requiredColumns) {
        if (!(col in records[0])) {
            throw new Error(`Coluna obrigatória ausente no CSV: ${col}`);
        }
    }

    if (verifyMediaExists && 'caminho_midia' in records[0]) {
        for (let i = 0; i < records.length; i++) {
            const mediaPath = records[i].caminho_midia;
            if (!mediaPath || !fs.existsSync(mediaPath)) {
                throw new Error(`Mídia não encontrada na linha ${i + 1}: ${mediaPath}`);
            }
        }
    }

    return records;
}

async function requireExplicitConfirmation(actionDescription, confirmFlag = false) {
    if (confirmFlag || process.env.CONFIRM_SENSITIVE_ACTION === 'YES') {
        return true;
    }

    if (!process.stdin.isTTY) {
        log('ERROR', 'Operação sensível bloqueada: passe --confirm ou CONFIRM_SENSITIVE_ACTION=YES.', {
            action: actionDescription,
        });
        return false;
    }

    const rl = readline.createInterface({
        input: process.stdin,
        output: process.stdout,
    });

    const answer = await new Promise((resolve) => {
        rl.question(`⚠️  CONFIRMAÇÃO OBRIGATÓRIA para '${actionDescription}'. Digite CONFIRMAR para prosseguir: `, resolve);
    });
    rl.close();

    return answer.trim() === 'CONFIRMAR';
}

module.exports = {
    sleep,
    log,
    parseFlags,
    loadAndValidateCsv,
    requireExplicitConfirmation,
};
