import 'package:firebase_auth/firebase_auth.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/foundation.dart';
import 'package:google_sign_in/google_sign_in.dart';

/// Google sign-in for the phone app. Desktop tests never call [prepare].
class GoogleAuth {
  GoogleAuth._();

  /// Web client id from the Thunder Firebase project. Needed so Android
  /// returns an ID token Firebase Auth will accept.
  static const serverClientId =
      '752081762762-m5cn0hf2umr8q9vomim2ut6f77mmkma8.apps.googleusercontent.com';

  static bool _googleReady = false;

  static bool get ready {
    try {
      return Firebase.apps.isNotEmpty;
    } catch (_) {
      return false;
    }
  }

  static User? get currentUser {
    if (!ready) return null;
    return FirebaseAuth.instance.currentUser;
  }

  static Future<void> prepare() async {
    if (Firebase.apps.isEmpty) {
      await Firebase.initializeApp();
    }
    if (_googleReady) return;
    await GoogleSignIn.instance.initialize(serverClientId: serverClientId);
    _googleReady = true;
  }

  static Future<User> signInWithGoogle() async {
    final account = await GoogleSignIn.instance.authenticate();
    final idToken = account.authentication.idToken;
    if (idToken == null || idToken.isEmpty) {
      throw FirebaseAuthException(
        code: 'missing-id-token',
        message: 'Google did not return a sign-in token.',
      );
    }
    final credential = GoogleAuthProvider.credential(idToken: idToken);
    final signedIn =
        await FirebaseAuth.instance.signInWithCredential(credential);
    final user = signedIn.user;
    if (user == null) {
      throw FirebaseAuthException(
        code: 'no-user',
        message: 'Google sign-in did not return an account.',
      );
    }
    return user;
  }

  static Future<User> reauthenticate() async {
    final user = currentUser;
    if (user == null) {
      throw FirebaseAuthException(
        code: 'no-user',
        message: 'Sign in before deleting the account.',
      );
    }
    final account = await GoogleSignIn.instance.authenticate();
    final idToken = account.authentication.idToken;
    if (idToken == null || idToken.isEmpty) {
      throw FirebaseAuthException(
        code: 'missing-id-token',
        message: 'Google did not return a sign-in token.',
      );
    }
    final credential = GoogleAuthProvider.credential(idToken: idToken);
    await user.reauthenticateWithCredential(credential);
    return user;
  }

  static Future<void> deleteSignedInUser() async {
    final user = currentUser;
    if (user != null) {
      await user.delete();
    }
    await signOut();
  }

  static Future<void> signOut() async {
    if (!kIsWeb && _googleReady) {
      await GoogleSignIn.instance.signOut();
    }
    if (ready) {
      await FirebaseAuth.instance.signOut();
    }
  }

  /// Farmer-facing text. An empty string means the person cancelled.
  static String messageFor(Object error) {
    if (error is GoogleSignInException) {
      switch (error.code) {
        case GoogleSignInExceptionCode.canceled:
        case GoogleSignInExceptionCode.interrupted:
          return '';
        case GoogleSignInExceptionCode.clientConfigurationError:
        case GoogleSignInExceptionCode.providerConfigurationError:
          return 'Google sign-in is not ready on this phone yet.';
        default:
          return 'Could not sign in. Check the internet and try again.';
      }
    }
    if (error is FirebaseAuthException) {
      if (error.code == 'network-request-failed') {
        return 'No internet. Turn on mobile data or Wi-Fi and try again.';
      }
      if (error.code == 'missing-id-token') {
        return 'Google sign-in is not ready on this phone yet.';
      }
    }
    return 'Could not sign in. Check the internet and try again.';
  }
}
