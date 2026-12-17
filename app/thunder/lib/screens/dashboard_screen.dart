import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../models/actuator_gun.dart';
import '../models/bird_census.dart';
import '../providers/connection_provider.dart';
import '../providers/dashboard_provider.dart';
import '../providers/setup_provider.dart';
import '../screens/add_guns_screen.dart';
import '../services/cubie_reach.dart';
import '../services/api_errors.dart';
import '../services/account_session.dart';
import '../services/google_auth.dart';
import '../services/thunder_api.dart';
import '../theme/thunder_theme.dart';
import '../widgets/bird_traffic_chart.dart';
import '../widgets/preview_controls.dart';
import '../widgets/cubie_link_banner.dart';
import '../widgets/remote_video_view.dart';
import '../widgets/thunder_widgets.dart';

class DashboardScreen extends ConsumerStatefulWidget {
  const DashboardScreen({super.key});

  @override
  ConsumerState<DashboardScreen> createState() => _DashboardScreenState();
}

class _DashboardScreenState extends ConsumerState<DashboardScreen>
    with WidgetsBindingObserver {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (ref.read(connectionProvider).prefsLoaded) {
        ref.read(setupProvider.notifier).syncGunsFromCubie();
      }
    });
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      ref.read(setupProvider.notifier).syncGunsFromCubie();
      ref.read(dashboardProvider.notifier).refresh();
    }
  }

  @override
  Widget build(BuildContext context) {
    ref.listen<ConnectionConfig>(connectionProvider, (prev, next) {
      if (next.prefsLoaded && prev?.prefsLoaded != true) {
        ref.read(setupProvider.notifier).syncGunsFromCubie();
        ref.read(dashboardProvider.notifier).refresh();
      }
    });
    ref.listen<DashboardStatus>(dashboardProvider, (prev, next) {
      if (next.cubieReachable && prev?.cubieReachable != true) {
        ref.read(setupProvider.notifier).syncGunsFromCubie();
      }
      if (ref.read(connectionProvider).mode == ConnectionMode.remote) return;
      if (next.cubieReachable &&
          next.staIp != null &&
          next.staIp!.isNotEmpty) {
        final url = normalizeCubieBaseUrl(next.staIp!);
        final host = Uri.tryParse(url)?.host ?? '';
        if (isCameraSideHost(host)) return;
        final conn = ref.read(connectionProvider);
        if (conn.baseUrl != url || conn.farmLanUrl != url) {
          final notifier = ref.read(connectionProvider.notifier);
          notifier.saveFarmLan(
            lanUrl: url,
            ssid: next.staSsid ?? conn.farmSsid,
          ).then((_) async {
            if (conn.baseUrl != url) {
              await notifier.useFarmLan();
              if (!context.mounted) return;
              await ref.read(setupProvider.notifier).syncGunsFromCubie();
            }
          });
        }
      }
    });
    final status = ref.watch(dashboardProvider);
    final setup = ref.watch(setupProvider);
    final guns = setup.guns;
    final operator = setup.operatorName;
    final remote = ref.watch(connectionProvider).mode == ConnectionMode.remote;
    final setupNote = remote
        ? null
        : _farmerSetupNote(setup.error, status.cubieReachable);
    final cam2 = ref.watch(cameraStreamUrlProvider(2));

    return Scaffold(
      appBar: ThunderAppBar(
        title: 'AXONYX THUNDER',
        subtitle: setup.visionNode?.id ?? 'THUNDER XE1',
        actions: [
          IconButton(
            icon: const Icon(Icons.settings_outlined),
            onPressed: () => _showSettings(context, ref),
          ),
          Padding(
            padding: const EdgeInsets.only(right: 12),
            child: Center(
              child: StatusChip(
                label: status.armed ? 'ARMED' : 'DISARMED',
                active: status.armed,
                alert: status.armed,
              ),
            ),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: () async {
          await ref.read(dashboardProvider.notifier).refresh();
          await ref.read(setupProvider.notifier).syncGunsFromCubie();
        },
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
          children: [
            if (_visionMismatch(setup.visionNode?.id, status.cubieVisionId)) ...[
              _wrongBoxBanner(
                context,
                expected: setup.visionNode?.id ?? '',
                live: status.cubieVisionId ?? '',
              ),
              const SizedBox(height: 12),
            ],
            if (status.leaseExpired) ...[
              _leaseExpiredBanner(context),
              const SizedBox(height: 12),
            ],
            const CubieLinkBanner(),
            if (operator.isNotEmpty) ...[
              const SizedBox(height: 10),
              Row(
                children: [
                  const Icon(Icons.person_outline,
                      size: 16, color: ThunderColors.textMuted),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      GoogleAuth.currentUser?.email == null
                          ? 'In charge: $operator'
                          : 'In charge: $operator · ${GoogleAuth.currentUser!.email}',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 13,
                        color: ThunderColors.textMuted,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                ],
              ),
            ],
            if (setupNote != null) ...[
              const SizedBox(height: 8),
              Text(
                setupNote,
                style: const TextStyle(color: ThunderColors.danger, fontSize: 13),
              ),
            ],
            const SizedBox(height: 16),
            _sectionTitle(context, 'LIVE CAMERA'),
            const CameraSweepCard(),
            const SizedBox(height: 8),
            _secondCameraRow(context, cam2),
            const SizedBox(height: 16),
            const TimedFireCard(),
            const SizedBox(height: 20),
            _sectionTitle(context, 'TODAY'),
            Row(
              children: [
                _statTile(
                  icon: Icons.flutter_dash,
                  label: 'Birds',
                  value: '${status.birdsToday}',
                ),
                const SizedBox(width: 10),
                _statTile(
                  icon: Icons.visibility_outlined,
                  label: 'Detections',
                  value: '${status.detections}',
                ),
              ],
            ),
            const SizedBox(height: 10),
            Row(
              children: [
                _statTile(
                  icon: Icons.bolt,
                  label: 'Last fire',
                  value: _ago(status.lastFireAgeSec),
                  caption: status.cooldownOk ? 'Ready' : 'Cooling down',
                ),
                const SizedBox(width: 10),
                _tempTile(status),
              ],
            ),
            if (_tempWarning(status, remote: remote) != null) ...[
              const SizedBox(height: 10),
              _noticeCard(_tempWarning(status, remote: remote)!),
            ],
            const SizedBox(height: 20),
            _sectionTitle(
              context,
              'BIRD TRAFFIC',
              trailing: _headerAction(
                icon: Icons.insights_rounded,
                label: 'Analytics & Photos',
                onPressed: () => context.push('/birds'),
              ),
            ),
            Card(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 16, 16, 12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    BirdTrafficChart(hourly: hourlyTraffic(status.traffic)),
                    if (status.traffic.isNotEmpty &&
                        status.birdsToday > status.traffic.length)
                      Padding(
                        padding: const EdgeInsets.only(top: 4),
                        child: Text(
                          'Graph shows the last ${status.traffic.length} timed detections',
                          style: const TextStyle(
                            fontSize: 11,
                            color: ThunderColors.textMuted,
                          ),
                        ),
                      ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 20),
            _sectionTitle(
              context,
              'GUNS',
              trailing: _headerAction(
                icon: Icons.add,
                label: 'Add gun',
                onPressed: guns.length >= 8
                    ? null
                    : () => addGunManually(context, ref),
              ),
            ),
            if (guns.isEmpty)
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Text(
                    setup.loading
                        ? 'Loading guns from the device…'
                        : 'No guns added yet. Tap Add gun and enter the ID printed on the gun.',
                    style: const TextStyle(color: ThunderColors.textMuted),
                  ),
                ),
              )
            else
              for (var i = 0; i < guns.length; i++)
                _gunCard(context, ref, guns[i], i),
            const SizedBox(height: 20),
            _sectionTitle(context, 'ACTIVITY'),
            _activityCard(status.events),
          ],
        ),
      ),
      bottomNavigationBar: ThunderBottomBar(
        children: [
          if (status.leaseExpired) ...[
            Material(
              color: ThunderColors.ferrariRed,
              borderRadius: BorderRadius.circular(8),
              child: InkWell(
                borderRadius: BorderRadius.circular(8),
                onTap: () => context.push('/subscription'),
                child: const Padding(
                  padding: EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                  child: Text(
                    'Package expired — tap to recharge',
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      color: Colors.white,
                      fontWeight: FontWeight.w700,
                      fontSize: 13,
                    ),
                  ),
                ),
              ),
            ),
            const SizedBox(height: 8),
          ],
          Row(
            children: [
              Expanded(
                flex: 5,
                child: OutlinedButton(
                  style: OutlinedButton.styleFrom(
                    minimumSize: const Size(0, 48),
                    padding: const EdgeInsets.symmetric(horizontal: 8),
                  ),
                  onPressed: status.leaseExpired
                      ? () => context.push('/subscription')
                      : () => _setArmed(context, ref, !status.armed),
                  child: Text(
                    status.armed ? 'DISARM' : 'ARM',
                    maxLines: 1,
                    softWrap: false,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                flex: 7,
                child: FilledButton.icon(
                  style: FilledButton.styleFrom(
                    minimumSize: const Size(0, 48),
                    padding: const EdgeInsets.symmetric(horizontal: 8),
                  ),
                  onPressed: status.leaseExpired
                      ? () => context.push('/subscription')
                      : status.armed
                          ? () => _confirmFire(context, ref)
                          : null,
                  icon: const Icon(Icons.bolt, size: 20),
                  label: Text(
                    status.leaseExpired ? 'RECHARGE' : 'FIRE NOW',
                    maxLines: 1,
                    softWrap: false,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              SizedBox(
                width: 48,
                height: 48,
                child: IconButton.filled(
                  style: IconButton.styleFrom(
                    backgroundColor: ThunderColors.ink,
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(8),
                    ),
                  ),
                  onPressed: () => _emergencyStop(context, ref),
                  icon: const Icon(Icons.stop, color: Colors.white),
                  tooltip: 'Emergency stop',
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  bool _visionMismatch(String? expected, String? live) {
    final a = (expected ?? '').trim().toUpperCase();
    final b = (live ?? '').trim().toUpperCase();
    if (a.isEmpty || b.isEmpty) return false;
    return a != b;
  }

  Widget _wrongBoxBanner(
    BuildContext context, {
    required String expected,
    required String live,
  }) {
    return Material(
      color: const Color(0xFF5C4A1A),
      borderRadius: BorderRadius.circular(12),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () => context.push('/devices'),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 14, 14, 14),
          child: Row(
            children: [
              const Icon(Icons.swap_horiz, color: Colors.white, size: 28),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text(
                      'Wrong box on 4G',
                      style: TextStyle(
                        color: Colors.white,
                        fontWeight: FontWeight.w800,
                        fontSize: 16,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      'Selected $expected but live link is $live. '
                      'Tap to open My devices and switch again.',
                      style: const TextStyle(
                        color: Colors.white,
                        fontSize: 13,
                        height: 1.3,
                      ),
                    ),
                  ],
                ),
              ),
              const Icon(Icons.chevron_right, color: Colors.white),
            ],
          ),
        ),
      ),
    );
  }

  Widget _leaseExpiredBanner(BuildContext context) {
    return Material(
      color: ThunderColors.ferrariRed,
      borderRadius: BorderRadius.circular(12),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () => context.push('/subscription'),
        child: const Padding(
          padding: EdgeInsets.fromLTRB(14, 14, 14, 14),
          child: Row(
            children: [
              Icon(Icons.warning_amber_rounded,
                  color: Colors.white, size: 28),
              SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Package expired',
                      style: TextStyle(
                        color: Colors.white,
                        fontWeight: FontWeight.w800,
                        fontSize: 16,
                      ),
                    ),
                    SizedBox(height: 2),
                    Text(
                      'Please recharge to arm and fire again.',
                      style: TextStyle(
                        color: Colors.white,
                        fontSize: 13,
                        height: 1.3,
                      ),
                    ),
                  ],
                ),
              ),
              Icon(Icons.chevron_right, color: Colors.white),
            ],
          ),
        ),
      ),
    );
  }

  Widget _sectionTitle(BuildContext context, String text, {Widget? trailing}) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 8, left: 2),
      child: Row(
        children: [
          Text(
            text,
            style: const TextStyle(
              fontSize: 12,
              fontWeight: FontWeight.w800,
              letterSpacing: 1.2,
              color: ThunderColors.textMuted,
            ),
          ),
          const Spacer(),
          if (trailing != null) trailing,
        ],
      ),
    );
  }

  Widget _headerAction({
    required IconData icon,
    required String label,
    required VoidCallback? onPressed,
  }) {
    return TextButton(
      style: TextButton.styleFrom(
        visualDensity: VisualDensity.compact,
        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
        minimumSize: const Size(0, 36),
        padding: const EdgeInsets.symmetric(horizontal: 8),
      ),
      onPressed: onPressed,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 18),
          const SizedBox(width: 4),
          Text(label),
        ],
      ),
    );
  }

  Widget _secondCameraRow(BuildContext context, String cam2) {
    return Card(
      child: InkWell(
        borderRadius: BorderRadius.circular(10),
        onTap: () => _fullscreenCam(context, 'CAMERA 2', cam2),
        child: const Padding(
          padding: EdgeInsets.symmetric(horizontal: 14, vertical: 12),
          child: Row(
            children: [
              Icon(Icons.videocam_off_outlined,
                  size: 20, color: ThunderColors.textMuted),
              SizedBox(width: 10),
              Expanded(
                child: Text(
                  'Camera 2 · not connected',
                  style: TextStyle(
                    fontSize: 13,
                    color: ThunderColors.textMuted,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
              Icon(Icons.chevron_right, color: ThunderColors.textMuted),
            ],
          ),
        ),
      ),
    );
  }

  Widget _statTile({
    required IconData icon,
    required String label,
    required String value,
    String? caption,
    Color? color,
  }) {
    final accent = color ?? ThunderColors.ferrariRed;
    return Expanded(
      child: Card(
        margin: EdgeInsets.zero,
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Row(
            children: [
              Container(
                width: 40,
                height: 40,
                decoration: BoxDecoration(
                  color: accent.withValues(alpha: 0.1),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Icon(icon, color: accent, size: 22),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      value,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontSize: 22,
                        fontWeight: FontWeight.w800,
                        height: 1.1,
                        color: color ?? ThunderColors.ink,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      caption == null ? label : '$label · $caption',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 12,
                        color: ThunderColors.textMuted,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _tempTile(DashboardStatus status) {
    final temp = status.socTempC;
    final state = (status.thermalState ?? '').toLowerCase();
    if (!status.cubieReachable || temp == null) {
      return _statTile(
        icon: Icons.thermostat,
        label: 'Temperature',
        value: '—',
        color: ThunderColors.textMuted,
      );
    }
    final Color color;
    final String caption;
    switch (state) {
      case 'hot':
        color = ThunderColors.danger;
        caption = 'Hot';
      case 'warm':
        color = ThunderColors.amberAlert;
        caption = 'Warm';
      default:
        color = const Color(0xFF2E7D32);
        caption = 'Normal';
    }
    return _statTile(
      icon: Icons.thermostat,
      label: 'Temp',
      value: '${temp.toStringAsFixed(0)}°C',
      caption: caption,
      color: color,
    );
  }

  String? _tempWarning(DashboardStatus status, {required bool remote}) {
    if (!status.cubieReachable) {
      return remote
          ? 'Paired. Waiting for the device’s 4G link.'
          : 'A Basic unit needs Thunder Wi-Fi or the farm Wi-Fi.';
    }
    switch ((status.thermalState ?? '').toLowerCase()) {
      case 'hot':
        return 'Too hot — detection and the gun are paused until it cools.';
      case 'warm':
        return 'Warm — the device is slowing down so it can cool.';
    }
    return null;
  }

  Widget _noticeCard(String text) {
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: ThunderColors.amberAlert.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(10),
        border: Border.all(
          color: ThunderColors.amberAlert.withValues(alpha: 0.4),
        ),
      ),
      child: Row(
        children: [
          const Icon(Icons.info_outline,
              color: ThunderColors.amberAlert, size: 20),
          const SizedBox(width: 10),
          Expanded(
            child: Text(text, style: const TextStyle(fontSize: 13, height: 1.3)),
          ),
        ],
      ),
    );
  }

  String _ago(double? sec) {
    if (sec == null) return '—';
    if (sec < 60) return '${sec.toStringAsFixed(0)}s ago';
    if (sec < 3600) return '${(sec / 60).floor()}m ago';
    return '${(sec / 3600).floor()}h ago';
  }

  Widget _gunCard(BuildContext context, WidgetRef ref, ActuatorGun gun, int i) {
    final ready = gun.status == GunStatus.ready;
    final color = ready ? const Color(0xFF2E7D32) : ThunderColors.textMuted;
    return Card(
      margin: const EdgeInsets.only(bottom: 8),
      child: InkWell(
        borderRadius: BorderRadius.circular(10),
        onTap: () => _openGunParams(context, ref, index: i),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Row(
            children: [
              Container(
                width: 44,
                height: 44,
                decoration: BoxDecoration(
                  color: ThunderColors.ferrariRed.withValues(alpha: 0.1),
                  shape: BoxShape.circle,
                ),
                child: const Icon(Icons.bolt, color: ThunderColors.ferrariRed),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      gun.id,
                      style: const TextStyle(
                        fontSize: 16,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      [
                        if (gun.slot != null) 'Slot ${gun.slot}',
                        if (gun.locked) 'Locked',
                        'Tap to change timings',
                      ].join(' · '),
                      style: const TextStyle(
                        fontSize: 12,
                        color: ThunderColors.textMuted,
                      ),
                    ),
                  ],
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                decoration: BoxDecoration(
                  color: color.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(20),
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Container(
                      width: 7,
                      height: 7,
                      decoration: BoxDecoration(
                        color: color,
                        shape: BoxShape.circle,
                      ),
                    ),
                    const SizedBox(width: 6),
                    Text(
                      _gunShortStatus(gun),
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                        color: color,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _activityCard(List<String> events) {
    if (events.isEmpty) {
      return const Card(
        child: Padding(
          padding: EdgeInsets.all(16),
          child: Text(
            'No activity yet',
            style: TextStyle(color: ThunderColors.textMuted),
          ),
        ),
      );
    }
    final shown = events.take(6).toList();
    return Card(
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: Column(
          children: [
            for (var i = 0; i < shown.length; i++) ...[
              _activityRow(shown[i]),
              if (i < shown.length - 1)
                const Divider(height: 1, indent: 16, endIndent: 16),
            ],
          ],
        ),
      ),
    );
  }

  Widget _activityRow(String raw) {
    final match = RegExp(r'^\[(\d{1,2}:\d{2})(?::\d{2})?\]\s*(.*)$').firstMatch(raw);
    final time = match?.group(1) ?? '';
    final text = _farmerEvent(match?.group(2) ?? raw);
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 48,
            child: Text(
              time,
              style: const TextStyle(
                fontSize: 12,
                fontWeight: FontWeight.w700,
                color: ThunderColors.textMuted,
              ),
            ),
          ),
          Expanded(
            child: Text(text, style: const TextStyle(fontSize: 13, height: 1.3)),
          ),
        ],
      ),
    );
  }

  String _farmerEvent(String text) {
    return text
        .replaceAll(RegExp(r'\s*[—-]\s*mqtt\b', caseSensitive: false), '')
        .replaceAll(RegExp(r'\bmqtt\b', caseSensitive: false), 'app')
        .replaceAll(RegExp(r'\bCubie\b', caseSensitive: false), 'device')
        .replaceAll(RegExp(r'\bLoRa\b', caseSensitive: false), 'radio')
        .trim();
  }

  Future<void> _setArmed(
    BuildContext context,
    WidgetRef ref,
    bool armed,
  ) async {
    try {
      await ref.read(dashboardProvider.notifier).setArmed(armed);
      if (armed) {
        try {
          await ref.read(thunderApiProvider).setTimedFire(hold: false);
        } catch (_) {}
      }
    } catch (e) {
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(cubieUserMessage(e, remote: ref.read(connectionProvider).mode == ConnectionMode.remote)),
            backgroundColor: ThunderColors.danger,
          ),
        );
      }
    }
  }

  Future<void> _emergencyStop(BuildContext context, WidgetRef ref) async {
    try {
      await ref.read(dashboardProvider.notifier).emergencyStop();
      try {
        await ref.read(thunderApiProvider).setTimedFire(hold: true);
      } catch (_) {}
    } catch (e) {
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(cubieUserMessage(e, remote: ref.read(connectionProvider).mode == ConnectionMode.remote)),
            backgroundColor: ThunderColors.danger,
          ),
        );
      }
    }
  }

  String _gunShortStatus(ActuatorGun g) {
    switch (g.status) {
      case GunStatus.ready:
        return 'Ready';
      case GunStatus.locked:
        return 'Locked';
      case GunStatus.firing:
        return 'Firing';
      case GunStatus.offline:
        return 'Offline';
      case GunStatus.pending:
        return 'Not tested';
    }
  }

  /// Connectivity is already on the green/find banner. Never dump URLs,
  /// host lookups, or `/api/…` paths onto the farmer dashboard.
  String? _farmerSetupNote(String? raw, bool deviceOnline) {
    if (raw == null || raw.isEmpty) return null;
    if (deviceOnline && hideOnDashboardWhenOnline(raw)) return null;
    if (cubieUnreachableError(raw)) return null;
    final msg = cubieUserMessage(raw);
    if (hideOnDashboardWhenOnline(msg)) return null;
    return msg;
  }

  void _fullscreenCam(BuildContext context, String label, String url) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => Scaffold(
          backgroundColor: Colors.black,
          appBar: AppBar(
            title: Text(label),
            backgroundColor: ThunderColors.burgundy,
          ),
          body: url.startsWith('webrtc')
              ? RemoteVideoView(
                  signalUrl: ref.read(connectionProvider).signalUrl,
                  signalToken: ref.read(connectionProvider).signalToken,
                  deviceUid: ref.read(connectionProvider).deviceUid,
                )
              : Center(
                  child: CameraTile(label: label, streamUrl: url),
                ),
        ),
      ),
    );
  }

  Future<void> _confirmFire(BuildContext context, WidgetRef ref) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (_) => AlertDialog(
        title: const Text('Manual fire?'),
        content: const Text(
          'This will fire the selected gun once.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('CANCEL'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('FIRE'),
          ),
        ],
      ),
    );
    if (ok == true) {
      try {
        final gun = ref.read(setupProvider).currentGun;
        await ref.read(dashboardProvider.notifier).manualFire(gunId: gun?.id);
      } catch (e) {
        if (context.mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: Text(cubieUserMessage(e, remote: ref.read(connectionProvider).mode == ConnectionMode.remote)),
              backgroundColor: ThunderColors.danger,
            ),
          );
        }
      }
    }
  }

  Future<void> _openGunParams(
    BuildContext context,
    WidgetRef ref, {
    int? index,
  }) async {
    if (index != null) {
      ref.read(setupProvider.notifier).selectGunIndex(index);
    }
    try {
      await ref.read(setupProvider.notifier).beginReconfigureGuns();
    } catch (e) {
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(cubieUserMessage(e, remote: ref.read(connectionProvider).mode == ConnectionMode.remote))),
        );
      }
    }
    if (context.mounted) context.push('/gun-params');
  }

  void _showSettings(BuildContext context, WidgetRef ref) {
    final bottom = MediaQuery.viewPaddingOf(context).bottom;
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (ctx) {
        final inset = MediaQuery.viewPaddingOf(ctx).bottom > bottom
            ? MediaQuery.viewPaddingOf(ctx).bottom
            : bottom;
        final sheetHeight = (MediaQuery.sizeOf(ctx).height - inset) * 0.92;
        return Padding(
          padding: EdgeInsets.only(bottom: inset),
          child: SizedBox(
            height: sheetHeight,
            child: ListView(
              padding: const EdgeInsets.fromLTRB(12, 16, 12, 12),
              children: [
              Semantics(
                header: true,
                child: Text('SETTINGS', style: labelCaps(context)),
              ),
              const SizedBox(height: 8),
              ListTile(
                leading: const Icon(Icons.devices_other),
                title: const Text('My devices'),
                subtitle: const Text('Switch boxes or add another'),
                onTap: () {
                  Navigator.pop(ctx);
                  context.push('/devices');
                },
              ),
              ListTile(
                leading: const Icon(Icons.payments_outlined),
                title: const Text('Subscription'),
                subtitle: const Text('Rent status and Razorpay pay'),
                onTap: () {
                  Navigator.pop(ctx);
                  context.push('/subscription');
                },
              ),
              ListTile(
                leading: const Icon(Icons.wifi_protected_setup),
                title: const Text('Device code'),
                subtitle: const Text('Enter again after a restart if firing fails'),
                onTap: () {
                  Navigator.pop(ctx);
                  context.push('/secret');
                },
              ),
              ListTile(
                leading: const Icon(Icons.logout),
                title: const Text('Sign out'),
                subtitle: Text(
                  GoogleAuth.currentUser?.email ?? 'Leave this Google sign-in',
                ),
                onTap: () async {
                  Navigator.pop(ctx);
                  await signOutAccount(ref);
                  if (context.mounted) context.go('/login');
                },
              ),
              if (GoogleAuth.currentUser != null)
                ListTile(
                  leading: const Icon(Icons.delete_forever_outlined),
                  title: const Text('Delete account'),
                  subtitle: const Text('Removes this Google login from Thunder'),
                  onTap: () async {
                    Navigator.pop(ctx);
                    final ok = await showDialog<bool>(
                      context: context,
                      builder: (dialogContext) => AlertDialog(
                        title: const Text('Delete account?'),
                        content: const SingleChildScrollView(
                          child: Text(
                            'This removes your Google sign-in from Thunder and the device list saved to this account. The box itself is not erased. You will type the device code again on the next phone. This cannot be undone.',
                          ),
                        ),
                        actions: [
                          TextButton(
                            onPressed: () => Navigator.pop(dialogContext, false),
                            child: const Text('Cancel'),
                          ),
                          TextButton(
                            onPressed: () => Navigator.pop(dialogContext, true),
                            child: const Text('Delete account'),
                          ),
                        ],
                      ),
                    );
                    if (ok != true || !context.mounted) return;
                    try {
                      await deleteAccount(ref);
                      if (context.mounted) context.go('/login');
                    } catch (error) {
                      if (!context.mounted) return;
                      final raw = error.toString();
                      final fromAuth = GoogleAuth.messageFor(error);
                      final message = raw.contains('permission-denied')
                          ? 'Could not delete the cloud profile. Deploy the updated Firestore rules, then try again.'
                          : (fromAuth.isEmpty
                              ? 'Could not delete the account.'
                              : fromAuth);
                      ScaffoldMessenger.of(context).showSnackBar(
                        SnackBar(content: Text(message)),
                      );
                    }
                  },
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}

class CameraSweepCard extends ConsumerStatefulWidget {
  const CameraSweepCard({super.key});

  @override
  ConsumerState<CameraSweepCard> createState() => _CameraSweepCardState();
}

class _CameraSweepCardState extends ConsumerState<CameraSweepCard> {
  bool _busy = false;
  bool _ensuredMotion = false;

  Future<void> _save({
    int? dwellSec,
    bool? targetSmallBirds,
    String? smallBirdsSensitivity,
  }) async {
    final status = ref.read(dashboardProvider);
    setState(() => _busy = true);
    try {
      await ref.read(thunderApiProvider).setCameraSweep(
            dwellSec: dwellSec ?? status.sweepDwellSec,
            motionTrack: true,
            targetSmallBirds: targetSmallBirds ?? status.targetSmallBirds,
            smallBirdsSensitivity:
                smallBirdsSensitivity ?? status.smallBirdsSensitivity,
          );
      await ref.read(dashboardProvider.notifier).refresh();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(cubieUserMessage(e, remote: ref.read(connectionProvider).mode == ConnectionMode.remote)),
            backgroundColor: ThunderColors.danger,
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  String _sensitivityGapLabel(String level) {
    switch (level) {
      case 'low':
        return 'At least 10 minutes between small-bird fires.';
      case 'high':
        return 'At least 2 minutes between small-bird fires.';
      case 'medium':
      default:
        return 'At least 5 minutes between small-bird fires.';
    }
  }

  Future<void> _nudge(double pan, double tilt) async {
    try {
      await ref.read(thunderApiProvider).nudgeCamera(pan: pan, tilt: tilt);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(cubieUserMessage(e, remote: ref.read(connectionProvider).mode == ConnectionMode.remote)),
            backgroundColor: ThunderColors.danger,
          ),
        );
      }
    }
  }

  Widget _liveView(DashboardStatus status) {
    final url = ref.watch(cameraStreamUrlProvider(1));
    final conn = ref.watch(connectionProvider);
    final Widget picture;
    if (!status.cubieReachable || url.isEmpty) {
      picture = const ColoredBox(
        color: Colors.black,
        child: Center(
          child: Text(
            'No video yet',
            style: TextStyle(color: Colors.white70, fontSize: 13),
          ),
        ),
      );
    } else if (url.startsWith('webrtc')) {
      picture = RemoteVideoView(
        key: ValueKey(conn.deviceUid),
        signalUrl: conn.signalUrl,
        signalToken: conn.signalToken,
        deviceUid: conn.deviceUid,
      );
    } else {
      picture = LocalPreview(url: url);
    }
    return ClipRRect(
      borderRadius: BorderRadius.circular(8),
      child: AspectRatio(aspectRatio: kPreviewAspect, child: picture),
    );
  }

  /// Pan/tilt can fail while the picture is already on screen.
  /// That used to stay as "the camera is not responding".
  String? _sweepBanner(DashboardStatus status) {
    final err = status.sweepError;
    if (err == null || err.isEmpty) return null;
    final text = cubieUserMessage(
      err,
      remote: ref.watch(connectionProvider).mode == ConnectionMode.remote,
      camera: true,
    );
    if (status.cameraOk && text.contains('not responding')) return null;
    return text;
  }

  String _stateLabel(DashboardStatus status) {
    if (status.detectionHeld && status.sweepState == 'turning') {
      return 'Turning — detection paused';
    }
    switch (status.sweepState) {
      case 'watching':
        return 'Watching';
      case 'turning':
        return 'Turning';
      case 'holding':
        return 'Holding for a bird';
      case 'manual':
        return 'Manual control';
      default:
        return status.sweepDwellSec == 0 ? 'Sweep off' : 'Sweep idle';
    }
  }

  @override
  Widget build(BuildContext context) {
    final status = ref.watch(dashboardProvider);
    final sweepBanner = _sweepBanner(status);
    final enabled = status.cubieReachable && !_busy;
    if (status.cubieReachable && !status.motionTrack && !_ensuredMotion && !_busy) {
      _ensuredMotion = true;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _save();
      });
    }
    final active = status.sweepState == 'watching' ||
        status.sweepState == 'turning' ||
        status.sweepState == 'holding';
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                const Text(
                  'CAMERA CONTROL',
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w800,
                    letterSpacing: 1.2,
                    color: ThunderColors.textMuted,
                  ),
                ),
                const Spacer(),
                Container(
                  width: 8,
                  height: 8,
                  decoration: BoxDecoration(
                    color: active
                        ? const Color(0xFF2E7D32)
                        : ThunderColors.textMuted,
                    shape: BoxShape.circle,
                  ),
                ),
                const SizedBox(width: 6),
                Text(
                  _stateLabel(status),
                  style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ],
            ),
            if (sweepBanner != null) ...[
              const SizedBox(height: 8),
              Text(
                sweepBanner,
                style: const TextStyle(color: ThunderColors.danger, fontSize: 13),
              ),
            ],
            const SizedBox(height: 12),
            _liveView(status),
            const SizedBox(height: 16),
            Center(
              child: _ArrowPad(
                enabled: enabled,
                onUp: () => _nudge(0, 0.45),
                onDown: () => _nudge(0, -0.45),
                onLeft: () => _nudge(-0.45, 0),
                onRight: () => _nudge(0.45, 0),
              ),
            ),
            const SizedBox(height: 20),
            const Text(
              'Auto sweep',
              style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 2),
            const Text(
              'How long the camera watches before it turns a little.',
              style: TextStyle(fontSize: 12, color: ThunderColors.textMuted),
            ),
            const SizedBox(height: 10),
            SegmentedButton<int>(
              showSelectedIcon: false,
              segments: const [
                ButtonSegment(value: 0, label: Text('Off')),
                ButtonSegment(value: 10, label: Text('10s')),
                ButtonSegment(value: 20, label: Text('20s')),
                ButtonSegment(value: 30, label: Text('30s')),
              ],
              selected: {status.sweepDwellSec},
              onSelectionChanged: enabled
                  ? (s) => _save(dwellSec: s.first)
                  : null,
              style: SegmentedButton.styleFrom(
                selectedBackgroundColor:
                    ThunderColors.ferrariRed.withValues(alpha: 0.12),
                selectedForegroundColor: ThunderColors.ferrariRed,
              ),
            ),
            const SizedBox(height: 8),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text(
                'Target Small Birds',
                style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
              ),
              subtitle: const Text(
                'When on, the gun also fires at the small birds.',
                style: TextStyle(fontSize: 12),
              ),
              value: status.targetSmallBirds,
              onChanged: enabled ? (v) => _save(targetSmallBirds: v) : null,
            ),
            if (status.targetSmallBirds) ...[
              const SizedBox(height: 4),
              const Text(
                'Small bird sensitivity',
                style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 2),
              Text(
                _sensitivityGapLabel(status.smallBirdsSensitivity),
                style: const TextStyle(fontSize: 12, color: ThunderColors.textMuted),
              ),
              const SizedBox(height: 10),
              SegmentedButton<String>(
                showSelectedIcon: false,
                segments: const [
                  ButtonSegment(value: 'low', label: Text('Low')),
                  ButtonSegment(value: 'medium', label: Text('Medium')),
                  ButtonSegment(value: 'high', label: Text('High')),
                ],
                selected: {
                  (status.smallBirdsSensitivity == 'low' ||
                          status.smallBirdsSensitivity == 'high')
                      ? status.smallBirdsSensitivity
                      : 'medium',
                },
                onSelectionChanged: enabled
                    ? (s) => _save(smallBirdsSensitivity: s.first)
                    : null,
                style: SegmentedButton.styleFrom(
                  selectedBackgroundColor:
                      ThunderColors.ferrariRed.withValues(alpha: 0.12),
                  selectedForegroundColor: ThunderColors.ferrariRed,
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _ArrowPad extends StatelessWidget {
  const _ArrowPad({
    required this.enabled,
    required this.onUp,
    required this.onDown,
    required this.onLeft,
    required this.onRight,
  });

  final bool enabled;
  final VoidCallback onUp;
  final VoidCallback onDown;
  final VoidCallback onLeft;
  final VoidCallback onRight;

  @override
  Widget build(BuildContext context) {
    const size = 184.0;
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        color: ThunderColors.paperWhite,
        shape: BoxShape.circle,
        border: Border.all(color: ThunderColors.border, width: 1.5),
      ),
      child: Stack(
        alignment: Alignment.center,
        children: [
          Align(
            alignment: Alignment.topCenter,
            child: _arrow(Icons.keyboard_arrow_up_rounded, onUp, 'Up'),
          ),
          Align(
            alignment: Alignment.bottomCenter,
            child: _arrow(Icons.keyboard_arrow_down_rounded, onDown, 'Down'),
          ),
          Align(
            alignment: Alignment.centerLeft,
            child: _arrow(Icons.keyboard_arrow_left_rounded, onLeft, 'Left'),
          ),
          Align(
            alignment: Alignment.centerRight,
            child: _arrow(Icons.keyboard_arrow_right_rounded, onRight, 'Right'),
          ),
          Container(
            width: 56,
            height: 56,
            decoration: BoxDecoration(
              color: enabled
                  ? ThunderColors.ferrariRed
                  : ThunderColors.textMuted.withValues(alpha: 0.4),
              shape: BoxShape.circle,
            ),
            child: const Icon(Icons.videocam, color: Colors.white, size: 26),
          ),
        ],
      ),
    );
  }

  Widget _arrow(IconData icon, VoidCallback onTap, String label) {
    return Padding(
      padding: const EdgeInsets.all(4),
      child: Material(
        color: Colors.transparent,
        shape: const CircleBorder(),
        child: InkWell(
          customBorder: const CircleBorder(),
          onTap: enabled ? onTap : null,
          child: SizedBox(
            width: 56,
            height: 56,
            child: Icon(
              icon,
              semanticLabel: label,
              size: 40,
              color: enabled ? ThunderColors.ink : ThunderColors.border,
            ),
          ),
        ),
      ),
    );
  }
}

class TimedFireCard extends ConsumerStatefulWidget {
  const TimedFireCard({super.key});

  @override
  ConsumerState<TimedFireCard> createState() => _TimedFireCardState();
}

class _TimedFireCardState extends ConsumerState<TimedFireCard> {
  /// Swipe up goes to the next value, swipe down goes back. 2 is the floor.
  static const _steps = [2, 5, 10, 15, 20, 30, 45, 60];
  static const _onColor = Color(0xFF2E7D32);

  Timer? _clock;
  Timer? _debounce;
  TimedFire? _state;
  int _minutes = 2;
  int? _until;
  bool _on = false;
  bool _busy = false;
  double _drag = 0;
  String? _error;

  @override
  void initState() {
    super.initState();
    _clock = Timer.periodic(const Duration(seconds: 1), (_) => _tick());
    WidgetsBinding.instance.addPostFrameCallback((_) => _load());
  }

  @override
  void dispose() {
    _clock?.cancel();
    _debounce?.cancel();
    super.dispose();
  }

  void _tick() {
    final left = _until;
    if (left == null || left <= 0 || !mounted) return;
    setState(() => _until = left - 1);
  }

  int _stepIndex(int minutes) {
    for (var i = 0; i < _steps.length; i++) {
      if (_steps[i] >= minutes) return i;
    }
    return _steps.length - 1;
  }

  void _apply(TimedFire next) {
    _state = next;
    _on = next.intervalMin >= 2;
    if (_on) _minutes = _steps[_stepIndex(next.intervalMin)];
    _until = next.enabled ? next.secondsUntil : null;
    _error = null;
  }

  String _friendly(Object e) => cubieUserMessage(
        e,
        remote: ref.read(connectionProvider).mode == ConnectionMode.remote,
      );

  Future<void> _load() async {
    try {
      final next = await ref.read(thunderApiProvider).timedFire();
      if (!mounted) return;
      setState(() => _apply(next));
    } catch (e) {
      if (!mounted) return;
      setState(() => _error = _friendly(e));
    }
  }

  Future<void> _send(int minutes) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      final gun = ref.read(setupProvider).currentGun?.id;
      final next = await ref.read(thunderApiProvider).setTimedFire(
            intervalMin: minutes,
            gunId: gun,
            hold: false,
          );
      if (!mounted) return;
      setState(() => _apply(next));
    } catch (e) {
      if (!mounted) return;
      setState(() => _error = _friendly(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _toggle(bool value) {
    HapticFeedback.selectionClick();
    _debounce?.cancel();
    setState(() {
      _on = value;
      if (!value) _until = null;
    });
    _send(value ? _minutes : 0);
  }

  void _stepBy(int direction) {
    final index = _stepIndex(_minutes);
    final next = (index + direction).clamp(0, _steps.length - 1);
    if (next == index) return;
    HapticFeedback.selectionClick();
    setState(() {
      _minutes = _steps[next];
      if (_on) _until = _minutes * 60;
    });
    if (_on) {
      _debounce?.cancel();
      _debounce = Timer(const Duration(milliseconds: 700), () {
        if (mounted && _on) _send(_minutes);
      });
    }
  }

  void _onDragUpdate(DragUpdateDetails d) {
    _drag += d.delta.dy;
    const threshold = 22.0;
    while (_drag <= -threshold) {
      _drag += threshold;
      _stepBy(1);
    }
    while (_drag >= threshold) {
      _drag -= threshold;
      _stepBy(-1);
    }
  }

  String _clockText(int seconds) {
    final m = seconds ~/ 60;
    final s = seconds % 60;
    return '$m:${s.toString().padLeft(2, '0')}';
  }

  String _caption(bool armed) {
    final state = _state;
    if (!_on) return 'Off — the gun fires only when a bird is seen.';
    if (state != null && state.hold) {
      return 'Paused after stop. Arm the device to continue.';
    }
    if (!armed) return 'Starts when the device is armed.';
    final left = _until;
    if (left == null) return 'Every $_minutes min';
    return 'Next fire in ${_clockText(left)}';
  }

  @override
  Widget build(BuildContext context) {
    final armed = ref.watch(dashboardProvider).armed;
    final active = _on && armed && !(_state?.hold ?? false);
    final accent = _on ? _onColor : ThunderColors.textMuted;
    final total = _minutes * 60;
    final remaining = (_until ?? total).clamp(0, total);
    final fraction = !_on ? 0.0 : (active ? remaining / total : 1.0);

    return Card(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 14, 16, 16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                const Text(
                  'TIMED FIRE',
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w800,
                    letterSpacing: 1.2,
                    color: ThunderColors.textMuted,
                  ),
                ),
                const Spacer(),
                AnimatedDefaultTextStyle(
                  duration: const Duration(milliseconds: 200),
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w800,
                    letterSpacing: 1,
                    color: accent,
                  ),
                  child: Text(_on ? 'ON' : 'OFF'),
                ),
                const SizedBox(width: 6),
                Switch(
                  value: _on,
                  onChanged: _busy ? null : _toggle,
                  thumbColor: WidgetStateProperty.all(Colors.white),
                  activeTrackColor: _onColor,
                  inactiveTrackColor: ThunderColors.border,
                  trackOutlineColor:
                      WidgetStateProperty.all(Colors.transparent),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Center(
              child: GestureDetector(
                behavior: HitTestBehavior.opaque,
                onVerticalDragUpdate: _onDragUpdate,
                onVerticalDragEnd: (_) => _drag = 0,
                onVerticalDragCancel: () => _drag = 0,
                child: SizedBox(
                  width: 210,
                  height: 210,
                  child: TweenAnimationBuilder<double>(
                    tween: Tween<double>(end: fraction),
                    duration: const Duration(milliseconds: 900),
                    curve: Curves.linear,
                    builder: (_, value, __) => CustomPaint(
                      painter: _TimerRingPainter(
                        fraction: value,
                        color: accent,
                        track: ThunderColors.border,
                        on: _on,
                      ),
                      child: Center(
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Icon(
                              Icons.keyboard_arrow_up_rounded,
                              size: 26,
                              color: ThunderColors.textMuted
                                  .withValues(alpha: 0.6),
                            ),
                            AnimatedSwitcher(
                              duration: const Duration(milliseconds: 180),
                              transitionBuilder: (child, anim) =>
                                  FadeTransition(
                                opacity: anim,
                                child: ScaleTransition(
                                  scale: Tween<double>(begin: 0.85, end: 1)
                                      .animate(anim),
                                  child: child,
                                ),
                              ),
                              child: Text(
                                '$_minutes',
                                key: ValueKey(_minutes),
                                style: TextStyle(
                                  fontSize: 72,
                                  height: 1,
                                  fontWeight: FontWeight.w300,
                                  color: _on
                                      ? ThunderColors.ink
                                      : ThunderColors.textMuted,
                                ),
                              ),
                            ),
                            const SizedBox(height: 2),
                            const Text(
                              'MIN',
                              style: TextStyle(
                                fontSize: 12,
                                letterSpacing: 1.6,
                                fontWeight: FontWeight.w700,
                                color: ThunderColors.textMuted,
                              ),
                            ),
                            Icon(
                              Icons.keyboard_arrow_down_rounded,
                              size: 26,
                              color: ThunderColors.textMuted
                                  .withValues(alpha: 0.6),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
            const SizedBox(height: 10),
            Text(
              _caption(armed),
              textAlign: TextAlign.center,
              style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 4),
            const Text(
              'Swipe up or down on the number to change the minutes.',
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 12, color: ThunderColors.textMuted),
            ),
            if ((_state?.lastError ?? '').isNotEmpty) ...[
              const SizedBox(height: 6),
              Text(
                cubieUserMessage(_state!.lastError),
                textAlign: TextAlign.center,
                style: const TextStyle(color: ThunderColors.danger, fontSize: 13),
              ),
            ],
            if (_error != null) ...[
              const SizedBox(height: 6),
              Text(
                _error!,
                textAlign: TextAlign.center,
                style: const TextStyle(color: ThunderColors.danger, fontSize: 13),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _TimerRingPainter extends CustomPainter {
  _TimerRingPainter({
    required this.fraction,
    required this.color,
    required this.track,
    required this.on,
  });

  final double fraction;
  final Color color;
  final Color track;
  final bool on;

  @override
  void paint(Canvas canvas, Size size) {
    final center = size.center(Offset.zero);
    final radius = size.width / 2 - 10;

    canvas.drawCircle(
      center,
      radius,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2
        ..color = track,
    );
    if (!on || fraction <= 0) return;

    final sweep = 2 * math.pi * fraction.clamp(0.0, 1.0);
    final rect = Rect.fromCircle(center: center, radius: radius);
    canvas.drawArc(
      rect,
      -math.pi / 2,
      sweep,
      false,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeCap = StrokeCap.round
        ..strokeWidth = 6
        ..color = color,
    );

    final angle = -math.pi / 2 + sweep;
    final tip = Offset(
      center.dx + radius * math.cos(angle),
      center.dy + radius * math.sin(angle),
    );
    canvas.drawCircle(
      tip,
      9,
      Paint()
        ..color = color.withValues(alpha: 0.35)
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 6),
    );
    canvas.drawCircle(tip, 5.5, Paint()..color = Colors.white);
    canvas.drawCircle(
      tip,
      5.5,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2
        ..color = color,
    );
  }

  @override
  bool shouldRepaint(_TimerRingPainter old) =>
      old.fraction != fraction || old.color != color || old.on != on;
}
