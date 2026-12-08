import * as Application from 'expo-application';

/** Version shown in the app and sent to the server (the web build has no native version). */
export const APP_VERSION = Application.nativeApplicationVersion ?? '2.0.1';
