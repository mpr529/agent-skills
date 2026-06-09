import { Command } from 'commander';
import { initAnalytics, trackEvent, flushAnalytics } from './analytics.js';

initAnalytics();

const program = new Command();

program
    .name('data-export')
    .description('Export data from Workiva')
    .version('1.0.0');

program
    .command('export')
    .description('Export a spreadsheet to CSV')
    .requiredOption('-s, --spreadsheet <id>', 'Spreadsheet ID to export')
    .option('-o, --output <path>', 'Output file path', './export.csv')
    .action(async (options: { spreadsheet: string; output: string }) => {
        trackEvent('export_command_invoked', {
            spreadsheetId: options.spreadsheet,
            outputPath: options.output,
        });

        console.log(`Exporting spreadsheet ${options.spreadsheet} to ${options.output}...`);
        // TODO: implement export logic
        console.log('Done.');

        await flushAnalytics();
    });

program.parse();
