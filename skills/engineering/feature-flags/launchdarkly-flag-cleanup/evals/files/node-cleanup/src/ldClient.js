import { init } from '@launchdarkly/node-server-sdk';

export const ldClient = init(process.env.LAUNCHDARKLY_SDK_KEY);
