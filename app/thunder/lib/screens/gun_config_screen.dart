import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../models/gun_params.dart';
import '../providers/connection_provider.dart';
import '../providers/dashboard_provider.dart';
import '../providers/setup_provider.dart';
import '../services/api_errors.dart';
import '../theme/thunder_theme.dart';
import '../widgets/cubie_link_banner.dart';
import '../widgets/thunder_widgets.dart';

class GunConfigScreen extends ConsumerStatefulWidget {
  const GunConfigScreen({super.key});

  @override
  ConsumerState<GunConfigScreen> createState() => _GunConfigScreenState();
}

class _GunConfigScreenState extends ConsumerState<GunConfigScreen> {
  bool _testing = false;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      ref.read(setupProvider.notifier).syncGunsFromCubie();
    });
  }

  void _handleBack() {
    final setup = ref.read(setupProvider);
    if (setup.reconfiguringGuns) {
      ref.read(setupProvider.notifier).endReconfigureGuns();
      if (context.canPop()) {
        context.pop();
      } else {
        context.go('/dashboard');
      }
      return;
    }
    if (context.canPop()) {
      context.pop();
    } else {
      context.go('/dashboard');
    }
  }

  Future<void> _saveParams() async {
    if (_saving || _testing) return;
    FocusScope.of(context).unfocus();
    await Future<void>.delayed(const Duration(milliseconds: 80));
    if (!mounted) return;
    final gun = ref.read(setupProvider).currentGun;
    if (gun == null) return;
    final live = ref.read(dashboardProvider);
    final conn = ref.read(connectionProvider);
    if (conn.useMock || !live.cubieReachable) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Device is not connected. Check the connection, then SAVE.',
          ),
          backgroundColor: ThunderColors.danger,
        ),
      );
      return;
    }
    setState(() => _saving = true);
    try {
      await ref.read(setupProvider.notifier).updateCurrentGunParams(gun.params);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            'Saved ${gun.id} on the device. Test fire uses these timings.',
          ),
        ),
      );
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(cubieUserMessage(e, remote: ref.read(connectionProvider).mode == ConnectionMode.remote)),
          backgroundColor: ThunderColors.danger,
        ),
      );
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _testFire() async {
    if (_testing || _saving) return;
    setState(() => _testing = true);
    try {
      final msg = await ref.read(setupProvider.notifier).testFireCurrentGun();
      if (!mounted) return;
      final failed = msg != null &&
          (msg.toLowerCase().contains('fail') ||
              msg.toLowerCase().contains('ack') ||
              msg.toLowerCase().contains('unauthorized'));
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            failed ? cubieUserMessage(
                msg,
                remote: ref.read(connectionProvider).mode == ConnectionMode.remote,
              ) : (msg ?? 'Test fire sent'),
          ),
          backgroundColor: failed ? ThunderColors.danger : null,
        ),
      );
    } finally {
      if (mounted) setState(() => _testing = false);
    }
  }

  Future<void> _finishSetup() async {
    final setup = ref.read(setupProvider);
    if (!setup.reconfiguringGuns && !setup.allGunsLockedAndTested) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Lock and test every gun before finishing setup.'),
        ),
      );
      return;
    }
    if (!setup.setupComplete) {
      await ref.read(setupProvider.notifier).completeSetup();
    }
    ref.read(setupProvider.notifier).endReconfigureGuns();
    if (mounted) context.go('/dashboard');
  }

  @override
  Widget build(BuildContext context) {
    final setup = ref.watch(setupProvider);
    final guns = setup.guns;
    final index = setup.safeGunIndex;
    final gun = setup.currentGun;
    final params = gun?.params ?? const GunParams();
    final locked = gun?.locked ?? false;
    final allDone = setup.allGunsLockedAndTested;
    final reconfiguring = setup.reconfiguringGuns;
    final busy = _testing || _saving;

    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) _handleBack();
      },
      child: Scaffold(
        appBar: ThunderAppBar(
          subtitle: reconfiguring
              ? 'GUN SETTINGS'
              : 'STEP 6 · GUN ${index + 1}/${guns.length}',
          showBack: true,
          onBack: _handleBack,
        ),
        floatingActionButton: guns.isEmpty
            ? null
            : _TestFireBubble(
                testing: _testing,
                enabled: !busy,
                onPressed: _testFire,
              ),
        floatingActionButtonLocation: FloatingActionButtonLocation.endFloat,
        bottomNavigationBar: guns.isEmpty
            ? null
            : ThunderBottomPanel(
                children: [
                      Row(
                        children: [
                          Expanded(
                            child: OutlinedButton.icon(
                              onPressed: busy
                                  ? null
                                  : () {
                                      final n = ref.read(setupProvider.notifier);
                                      if (locked) {
                                        n.unlockCurrentGun();
                                      } else {
                                        n.lockCurrentGun();
                                      }
                                    },
                              icon: Icon(
                                locked ? Icons.lock_open : Icons.lock_outline,
                                size: 18,
                              ),
                              label: Text(locked ? 'UNLOCK' : 'LOCK'),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: FilledButton.icon(
                              onPressed: locked || busy ? null : _saveParams,
                              icon: _saving
                                  ? const SizedBox(
                                      width: 16,
                                      height: 16,
                                      child: CircularProgressIndicator(
                                        strokeWidth: 2,
                                        color: Colors.white,
                                      ),
                                    )
                                  : const Icon(Icons.save_outlined, size: 18),
                              label: Text(_saving ? 'SAVING…' : 'SAVE'),
                            ),
                          ),
                        ],
                      ),
                      if (!reconfiguring) ...[
                        const SizedBox(height: 8),
                        if (index < guns.length - 1)
                          FilledButton(
                            onPressed: busy
                                ? null
                                : () => ref
                                    .read(setupProvider.notifier)
                                    .selectGunIndex(index + 1),
                            child: Text('NEXT GUN — ${guns[index + 1].id}'),
                          )
                        else
                          FilledButton(
                            onPressed: allDone && !busy ? _finishSetup : null,
                            child: const Text('COMPLETE SETUP → DASHBOARD'),
                          ),
                      ],
                    ],
                  ),
        body: setup.loading && guns.isEmpty
            ? const Center(child: CircularProgressIndicator())
            : guns.isEmpty
                ? const Padding(
                    padding: EdgeInsets.all(24),
                    child: Center(
                      child: Text(
                        'No guns added yet. Go back, add a gun, then come back here.',
                        textAlign: TextAlign.center,
                      ),
                    ),
                  )
                : SingleChildScrollView(
                    padding: const EdgeInsets.fromLTRB(20, 16, 20, 24),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        const CubieLinkBanner(),
                        if (!reconfiguring) ...[
                          const SizedBox(height: 12),
                          const StepProgress(current: 6, total: 7),
                        ],
                        const SizedBox(height: 16),
                        if (gun != null)
                          Text(
                            gun.id,
                            style: const TextStyle(
                              fontSize: 18,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        const SizedBox(height: 8),
                        Row(
                          children: [
                            Text('TIMINGS', style: labelCaps(context)),
                            const Spacer(),
                            if (gun != null) ...[
                              StatusChip(
                                label: gun.locked ? 'LOCKED' : 'EDITING',
                                active: gun.locked,
                              ),
                              const SizedBox(width: 8),
                              StatusChip(
                                label: gun.tested ? 'TESTED' : 'NOT TESTED',
                                active: gun.tested,
                              ),
                            ],
                          ],
                        ),
                        const SizedBox(height: 8),
                        Text(
                          locked
                              ? 'Unlock to change timings. Test fire uses the last saved values.'
                              : 'Type a number or tap + / −, then Save. Hold + or − to run faster.',
                          style: Theme.of(context)
                              .textTheme
                              .bodyMedium
                              ?.copyWith(
                                fontSize: 13,
                                color: ThunderColors.textMuted,
                              ),
                        ),
                        if (!reconfiguring && !allDone) ...[
                          const SizedBox(height: 8),
                          Text(
                            'Save, then tap the test bubble. Lock when the shot looks right.',
                            style: labelCaps(context),
                          ),
                        ],
                        if (guns.length > 1) ...[
                          const SizedBox(height: 12),
                          SingleChildScrollView(
                            scrollDirection: Axis.horizontal,
                            child: Row(
                              children: List.generate(guns.length, (i) {
                                final g = guns[i];
                                return Padding(
                                  padding: const EdgeInsets.only(right: 8),
                                  child: ChoiceChip(
                                    label: Text(g.id),
                                    selected: i == index,
                                    onSelected: busy
                                        ? null
                                        : (_) => ref
                                            .read(setupProvider.notifier)
                                            .selectGunIndex(i),
                                  ),
                                );
                              }),
                            ),
                          ),
                        ],
                        const SizedBox(height: 16),
                        Card(
                          child: Padding(
                            padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
                            child: Column(
                              children: [
                                _value(ref, 'Purge', params.pf, 0, 30000, 100,
                                    'ms', locked, (v) => params.copyWith(pf: v)),
                                _value(ref, 'Gas burst', params.gf, 50, 1000, 1,
                                    'ms', locked, (v) => params.copyWith(gf: v)),
                                _value(ref, 'Pulses', params.gp, 1, 10, 1, '×',
                                    locked, (v) => params.copyWith(gp: v)),
                                _value(ref, 'Pulse gap', params.gg, 25, 2000, 5,
                                    'ms', locked, (v) => params.copyWith(gg: v)),
                                _value(ref, 'Settle', params.sd, 0, 8000, 50,
                                    'ms', locked, (v) => params.copyWith(sd: v)),
                                _value(ref, 'Spark', params.sk, 200, 2000, 10,
                                    'ms', locked, (v) => params.copyWith(sk: v)),
                                _value(ref, 'Retries', params.sr, 1, 5, 1, '×',
                                    locked, (v) => params.copyWith(sr: v)),
                                _value(ref, 'Spark gap', params.sg, 100, 1000, 10,
                                    'ms', locked, (v) => params.copyWith(sg: v)),
                                _value(ref, 'Exhaust', params.ex, 1000, 30000, 100,
                                    'ms', locked, (v) => params.copyWith(ex: v)),
                                _value(ref, 'Cooldown', params.cd, 2000, 20000, 100,
                                    'ms', locked, (v) => params.copyWith(cd: v)),
                              ],
                            ),
                          ),
                        ),
                        const SizedBox(height: 72),
                      ],
                    ),
                  ),
      ),
    );
  }

  Widget _value(
    WidgetRef ref,
    String label,
    int value,
    int min,
    int max,
    int step,
    String unit,
    bool locked,
    GunParams Function(int) update,
  ) {
    return ParamValueRow(
      label: label,
      value: value,
      min: min,
      max: max,
      step: step,
      unit: unit,
      enabled: !locked,
      onChanged: (v) {
        ref.read(setupProvider.notifier).previewCurrentGunParams(update(v));
      },
    );
  }
}

/// Round test-fire control. Docks above the bottom bar so it never covers Save.
class _TestFireBubble extends StatelessWidget {
  const _TestFireBubble({
    required this.testing,
    required this.enabled,
    required this.onPressed,
  });

  final bool testing;
  final bool enabled;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: testing ? 'Firing…' : 'Test fire this gun',
      child: Material(
        elevation: 8,
        shadowColor: Colors.black26,
        shape: const CircleBorder(),
        color: enabled
            ? ThunderColors.burgundy
            : ThunderColors.burgundy.withValues(alpha: 0.45),
        child: InkWell(
          customBorder: const CircleBorder(),
          onTap: enabled ? onPressed : null,
          child: SizedBox(
            width: 64,
            height: 64,
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                if (testing)
                  const SizedBox(
                    width: 22,
                    height: 22,
                    child: CircularProgressIndicator(
                      strokeWidth: 2,
                      color: Colors.white,
                    ),
                  )
                else
                  const Icon(
                    Icons.local_fire_department,
                    color: Colors.white,
                    size: 22,
                  ),
                const SizedBox(height: 2),
                Text(
                  testing ? '…' : 'TEST',
                  style: const TextStyle(
                    color: Colors.white,
                    fontSize: 9,
                    fontWeight: FontWeight.w700,
                    letterSpacing: 0.8,
                    height: 1,
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
