import { analytics } from '@workiva/analytics';
import { AmplitudeCLIProvider } from '@workiva/analytics/cli-sdk';
import { Command } from 'commander';

const apiKey = process.env.AMPLITUDE_API_KEY;
if (apiKey) {
    new AmplitudeCLIProvider({ apiKey, appName: 'data-export', logLevel: 1 as never }).register();
}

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
        analytics.track({
            event_type: 'Export Spreadsheet',
            event_properties: {
                spreadsheet_id: options.spreadsheet,
                output_path: options.output,
            },
        });

        console.log(`Exporting spreadsheet ${options.spreadsheet} to ${options.output}...`);
        // TODO: implement export logic
        console.log('Done.');
    });

await program.parseAsync();
await analytics.flush();