import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'providers/connection_provider.dart';
import 'providers/dashboard_provider.dart';
import 'providers/setup_provider.dart';
import 'router/app_router.dart';
import 'services/fleet_directory.dart';
import 'theme/thunder_theme.dart';

class AxonyxThunderApp extends ConsumerWidget {
  const AxonyxThunderApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final router = ref.watch(appRouterProvider);
    return _FleetBinder(
      child: MaterialApp.router(
        title: 'Axonyx Thunder',
        debugShowCheckedModeBanner: false,
        theme: buildThunderTheme(),
        routerConfig: router,
      ),
    );
  }
}

/// Writes the open Thunder box under the signed-in Google account.
class _FleetBinder extends ConsumerWidget {
  const _FleetBinder({required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    ref.listen<SetupState>(setupProvider, (previous, next) {
      FleetDirectory.rememberDevices(
        FleetDirectory.linksFor(
          vision: next.visionNode,
          operatorName: next.operatorName,
          roster: next.roster,
        ),
      );
    });
    ref.listen(dashboardProvider, (previous, next) {
      final setup = ref.read(setupProvider);
      final fromPing = next.cubieVisionId ?? '';
      final id = fromPing.isNotEmpty ? fromPing : (setup.visionNode?.id ?? '');
      final link = ref.read(connectionProvider).mode == ConnectionMode.remote
          ? '4g'
          : 'wifi';
      FleetDirectory.reportStatus(
        deviceId: id,
        online: next.cubieReachable,
        link: link,
      );
    });
    return child;
  }
}
