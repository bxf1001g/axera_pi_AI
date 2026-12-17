import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../providers/connection_provider.dart';
import '../providers/setup_provider.dart';
import 'fleet_directory.dart';
import 'google_auth.dart';

/// Signs out. The pairing code stays in secure storage on this phone.
Future<void> signOutAccount(WidgetRef ref) async {
  final setup = ref.read(setupProvider);
  await FleetDirectory.rememberDevices(
    FleetDirectory.linksFor(
      vision: setup.visionNode,
      operatorName: setup.operatorName,
      roster: setup.roster,
    ),
  );
  await GoogleAuth.signOut();
  FleetDirectory.resetMemory();
  ref.read(setupProvider.notifier).clearAccountOverview();
}

/// Deletes the Firebase user and the Thunder profile this app created.
/// Billing invoices stay on the server. Requires a fresh Google sign-in.
Future<void> deleteAccount(WidgetRef ref) async {
  await GoogleAuth.reauthenticate();
  await FleetDirectory.deleteSignedInAccount();
  await ref.read(setupProvider.notifier).clearLocalSession();
  await ref.read(connectionProvider.notifier).forgetLink();
  await GoogleAuth.deleteSignedInUser();
}
