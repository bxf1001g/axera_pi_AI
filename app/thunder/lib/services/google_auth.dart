import 'package:firebase_auth/firebase_auth.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/foundation.dart';
import 'package:google_sign_in/google_sign_in.dart';

/// Signed-in identity for tests. Production leaves this unset.
class AuthProbe {
  const AuthProbe({required this.ready, this.uid});

  final bool ready;
  final String? uid;
}

/// Google sign-in for the phone app. Desktop tests never call [prepare].
class GoogleAuth {
  GoogleAuth._();

  /// Web client id from the Thunder Firebase project. Needed so Android
  /// returns an ID token Firebase Auth will accept.
  static const serverClientId =
      '752081762762-m5cn0hf2umr8q9vomim2ut6f77mmkma8.apps.googleusercontent.com';

  static bool _googleReady = false;
  static AuthProbe? _probe;

  /// When set, [signInWithGoogle] runs this instead of Google.
  @visibleForTesting
  static Future<void> Function()? debugSignIn;

  /// Firebase Auth is live only when no test probe is installed.
  static bool get usesLiveFirebase => _probe == null && ready;

  @visibleForTesting
  static void debugInstallProbe({required bool ready, String? uid}) {
    _probe = AuthProbe(ready: ready, uid: uid);
  }

  @visibleForTesting
  static void debugClearProbe() {
    _probe = null;
    debugSignIn = null;
  }

  static bool get ready {
    final probe = _probe;
    if (probe != null) return probe.ready;
    try {
      return Firebase.apps.isNotEmpty;
    } catch (_) {
      return false;
    }
  }

  /// Verified account id. A test probe supplies this without a Firebase user.
  static String? get signedInUid {
    final probe = _probe;
    if (probe != null) {
      if (!probe.ready) return null;
      final uid = probe.uid;
      if (uid == null || uid.isEmpty) return null;
      return uid;
    }
    return currentUser?.uid;
  }

  static User? get currentUser {
    if (_probe != null) return null;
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

  static Future<void> signInWithGoogle() async {
    final hook = debugSignIn;
    if (hook != null) {
      await hook();
      return;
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
    final signedIn =
        await FirebaseAuth.instance.signInWithCredential(credential);
    final user = signedIn.user;
    if (user == null) {
      throw FirebaseAuthException(
        code: 'no-user',
        message: 'Google sign-in did not return an account.',
      );
    }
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
    if (_probe != null) {
      _probe = AuthProbe(ready: _probe!.ready, uid: null);
      return;
    }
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
