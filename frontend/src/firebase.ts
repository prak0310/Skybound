import { initializeApp } from "firebase/app";
import { getAuth } from "firebase/auth";

const firebaseConfig = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY,
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN,
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID,
  appId: import.meta.env.VITE_FIREBASE_APP_ID,
};

// Basic guard so the app fails loudly if config is missing.
if (!firebaseConfig.apiKey || !firebaseConfig.authDomain || !firebaseConfig.projectId) {
  // eslint-disable-next-line no-console
  console.warn(
    "[firebase] VITE_FIREBASE_API_KEY / AUTH_DOMAIN / PROJECT_ID are not set. " +
      "Login will not work until you configure them.",
  );
}

const app = initializeApp(firebaseConfig);

export const auth = getAuth(app);

