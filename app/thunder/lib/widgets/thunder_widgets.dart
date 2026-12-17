import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';

import '../models/actuator_gun.dart';
import '../theme/thunder_theme.dart';
import 'mjpeg_stream_view.dart';

/// Bottom action area that clears the system navigation bar / gesture inset.
class ThunderBottomBar extends StatelessWidget {
  const ThunderBottomBar({super.key, required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final mq = MediaQuery.of(context);
    // viewPadding still names the system bar when a parent has already
    // consumed MediaQuery.padding (bottom sheets and the keyboard).
    final bottom = mq.viewPadding.bottom > mq.padding.bottom
        ? mq.viewPadding.bottom
        : mq.padding.bottom;
    return Padding(
      padding: EdgeInsets.fromLTRB(20, 8, 20, 12 + bottom),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: children,
      ),
    );
  }
}

/// Bottom actions that stay fully tappable on a short landscape screen.
class ThunderBottomPanel extends StatelessWidget {
  const ThunderBottomPanel({super.key, required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final bar = ThunderBottomBar(children: children);
    final height = MediaQuery.sizeOf(context).height;
    if (height >= 520) return bar;
    return SizedBox(
      height: height * 0.5,
      child: SingleChildScrollView(child: bar),
    );
  }
}

/// Scrollable setup content with optional pinned bottom actions.
class SetupPageLayout extends StatelessWidget {
  const SetupPageLayout({
    super.key,
    required this.body,
    this.bottomActions = const [],
  });

  final Widget body;
  final List<Widget> bottomActions;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Expanded(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(20, 20, 20, 8),
            child: body,
          ),
        ),
        if (bottomActions.isNotEmpty)
          ThunderBottomBar(children: bottomActions),
      ],
    );
  }
}

class ThunderAppBar extends StatelessWidget implements PreferredSizeWidget {
  const ThunderAppBar({
    super.key,
    this.title = 'AXONYX THUNDER',
    this.subtitle,
    this.actions,
    this.showBack = false,
    this.onBack,
    this.backFallback,
  });

  final String title;
  final String? subtitle;
  final List<Widget>? actions;
  final bool showBack;
  final VoidCallback? onBack;
  final String? backFallback;

  @override
  Size get preferredSize => Size.fromHeight(subtitle != null ? 72 : kToolbarHeight);

  @override
  Widget build(BuildContext context) {
    return AppBar(
      automaticallyImplyLeading: false,
      leading: showBack
          ? IconButton(
              icon: const Icon(Icons.arrow_back),
              onPressed: onBack ??
                  () {
                    final router = GoRouter.of(context);
                    if (router.canPop()) {
                      router.pop();
                    } else if (backFallback != null) {
                      router.go(backFallback!);
                    }
                  },
            )
          : null,
      title: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            title,
            style: const TextStyle(
              fontSize: 16,
              fontWeight: FontWeight.w700,
              letterSpacing: 1.5,
            ),
          ),
          if (subtitle != null)
            Text(
              subtitle!,
              style: const TextStyle(
                fontSize: 11,
                fontWeight: FontWeight.w400,
                letterSpacing: 0.5,
                color: Colors.white70,
              ),
            ),
        ],
      ),
      actions: actions,
    );
  }
}

class StatusChip extends StatelessWidget {
  const StatusChip({
    super.key,
    required this.label,
    this.active = false,
    this.alert = false,
  });

  final String label;
  final bool active;
  final bool alert;

  @override
  Widget build(BuildContext context) {
    Color bg;
    Color fg;
    if (alert) {
      bg = ThunderColors.amberAlert.withValues(alpha: 0.2);
      fg = ThunderColors.amberAlert;
    } else if (active) {
      bg = ThunderColors.oliveAccent.withValues(alpha: 0.15);
      fg = ThunderColors.oliveAccent;
    } else {
      bg = ThunderColors.border;
      fg = ThunderColors.textMuted;
    }
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(6),
        border: Border.all(color: fg.withValues(alpha: 0.4)),
      ),
      child: Text(
        label,
        style: TextStyle(
          fontSize: 11,
          fontWeight: FontWeight.w700,
          letterSpacing: 0.8,
          color: fg,
        ),
      ),
    );
  }
}

class StepProgress extends StatelessWidget {
  const StepProgress({super.key, required this.current, required this.total});

  final int current;
  final int total;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: List.generate(total, (i) {
        final done = i < current;
        final active = i == current;
        return Expanded(
          child: Container(
            height: 3,
            margin: EdgeInsets.only(right: i < total - 1 ? 4 : 0),
            decoration: BoxDecoration(
              color: done || active
                  ? ThunderColors.oliveAccent
                  : ThunderColors.border,
              borderRadius: BorderRadius.circular(2),
            ),
          ),
        );
      }),
    );
  }
}

class ParamValueRow extends StatefulWidget {
  const ParamValueRow({
    super.key,
    required this.label,
    required this.value,
    required this.min,
    required this.max,
    required this.unit,
    required this.onChanged,
    this.step = 1,
    this.enabled = true,
  });

  final String label;
  final int value;
  final int min;
  final int max;
  final int step;
  final String unit;
  final ValueChanged<int> onChanged;
  final bool enabled;

  @override
  State<ParamValueRow> createState() => _ParamValueRowState();
}

class _ParamValueRowState extends State<ParamValueRow> {
  late final TextEditingController _controller;
  late final FocusNode _focus;
  Timer? _repeat;

  @override
  void initState() {
    super.initState();
    _controller = TextEditingController(text: '${widget.value}');
    _focus = FocusNode()..addListener(_onFocus);
  }

  @override
  void didUpdateWidget(ParamValueRow oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!_focus.hasFocus && widget.value != oldWidget.value) {
      final next = '${widget.value}';
      if (_controller.text != next) _controller.text = next;
    }
  }

  @override
  void dispose() {
    _stopRepeat();
    _focus.removeListener(_onFocus);
    _focus.dispose();
    _controller.dispose();
    super.dispose();
  }

  void _onFocus() {
    if (_focus.hasFocus) {
      _controller.selection = TextSelection(
        baseOffset: 0,
        extentOffset: _controller.text.length,
      );
      return;
    }
    _commitText();
  }

  int _clamp(int v) {
    if (v < widget.min) return widget.min;
    if (v > widget.max) return widget.max;
    return v;
  }

  void _commitText() {
    final parsed = int.tryParse(_controller.text.trim());
    if (parsed == null) {
      _controller.text = '${widget.value}';
      return;
    }
    final next = _clamp(parsed);
    if (_controller.text != '$next') _controller.text = '$next';
    if (next != widget.value) widget.onChanged(next);
  }

  void _nudge(int direction) {
    if (!widget.enabled) return;
    final next = _clamp(widget.value + direction * widget.step);
    if (next == widget.value) return;
    _controller.text = '$next';
    widget.onChanged(next);
  }

  void _startRepeat(int direction) {
    _nudge(direction);
    _repeat?.cancel();
    _repeat = Timer.periodic(const Duration(milliseconds: 70), (_) {
      _nudge(direction);
    });
  }

  void _stopRepeat() {
    _repeat?.cancel();
    _repeat = null;
  }

  @override
  Widget build(BuildContext context) {
    final canDown = widget.enabled && widget.value > widget.min;
    final canUp = widget.enabled && widget.value < widget.max;
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Row(
        children: [
          SizedBox(
            width: 88,
            child: Text(
              widget.label,
              style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                    fontSize: 13,
                    color: widget.enabled
                        ? ThunderColors.navyGreen
                        : ThunderColors.textMuted,
                  ),
            ),
          ),
          _StepButton(
            icon: Icons.remove,
            enabled: canDown,
            onNudge: () => _nudge(-1),
            onStartRepeat: () => _startRepeat(-1),
            onEndRepeat: _stopRepeat,
          ),
          const SizedBox(width: 6),
          Expanded(
            child: TextField(
              controller: _controller,
              focusNode: _focus,
              enabled: widget.enabled,
              keyboardType: TextInputType.number,
              textAlign: TextAlign.center,
              inputFormatters: [FilteringTextInputFormatter.digitsOnly],
              style: const TextStyle(
                fontSize: 16,
                fontWeight: FontWeight.w700,
                color: ThunderColors.ink,
              ),
              decoration: InputDecoration(
                isDense: true,
                contentPadding: const EdgeInsets.symmetric(
                  horizontal: 6,
                  vertical: 10,
                ),
                filled: true,
                fillColor: widget.enabled
                    ? ThunderColors.paperWhite
                    : ThunderColors.border.withValues(alpha: 0.35),
                border: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(8),
                  borderSide: const BorderSide(color: ThunderColors.border),
                ),
                enabledBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(8),
                  borderSide: const BorderSide(color: ThunderColors.border),
                ),
                focusedBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(8),
                  borderSide: const BorderSide(color: ThunderColors.ferrariRed),
                ),
                disabledBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(8),
                  borderSide: const BorderSide(color: ThunderColors.border),
                ),
              ),
              onSubmitted: (_) => _commitText(),
            ),
          ),
          const SizedBox(width: 6),
          _StepButton(
            icon: Icons.add,
            enabled: canUp,
            onNudge: () => _nudge(1),
            onStartRepeat: () => _startRepeat(1),
            onEndRepeat: _stopRepeat,
          ),
          const SizedBox(width: 8),
          SizedBox(
            width: 28,
            child: Text(
              widget.unit,
              style: const TextStyle(
                fontSize: 12,
                fontWeight: FontWeight.w600,
                color: ThunderColors.textMuted,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _StepButton extends StatelessWidget {
  const _StepButton({
    required this.icon,
    required this.enabled,
    required this.onNudge,
    required this.onStartRepeat,
    required this.onEndRepeat,
  });

  final IconData icon;
  final bool enabled;
  final VoidCallback onNudge;
  final VoidCallback onStartRepeat;
  final VoidCallback onEndRepeat;

  @override
  Widget build(BuildContext context) {
    return Listener(
      onPointerUp: (_) => onEndRepeat(),
      onPointerCancel: (_) => onEndRepeat(),
      child: Material(
        color: enabled
            ? ThunderColors.burgundy
            : ThunderColors.burgundy.withValues(alpha: 0.28),
        shape: const CircleBorder(),
        child: InkWell(
          customBorder: const CircleBorder(),
          onTap: enabled ? onNudge : null,
          onLongPress: enabled ? onStartRepeat : null,
          child: SizedBox(
            width: 36,
            height: 36,
            child: Icon(icon, size: 18, color: Colors.white),
          ),
        ),
      ),
    );
  }
}

class GunListTile extends StatelessWidget {
  const GunListTile({
    super.key,
    required this.gun,
    required this.selected,
    required this.onTap,
    this.onRemove,
  });

  final ActuatorGun gun;
  final bool selected;
  final VoidCallback onTap;
  final VoidCallback? onRemove;

  @override
  Widget build(BuildContext context) {
    final id = gun.id;
    final locked = gun.locked;
    final tested = gun.tested;
    String status;
    if (locked && tested) {
      status = 'LOCKED';
    } else if (tested) {
      status = 'READY';
    } else {
      status = 'PENDING';
    }
    return Card(
      margin: const EdgeInsets.only(bottom: 8),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(10),
        side: BorderSide(
          color: selected ? ThunderColors.oliveAccent : ThunderColors.border,
          width: selected ? 1.5 : 1,
        ),
      ),
      child: ListTile(
        onTap: onTap,
        title: Text(
          id,
          style: const TextStyle(fontWeight: FontWeight.w600),
        ),
        subtitle: Text(status, style: labelCaps(context)),
        trailing: onRemove != null
            ? IconButton(
                icon: const Icon(Icons.close, size: 20),
                onPressed: onRemove,
              )
            : StatusChip(label: status, active: tested),
      ),
    );
  }
}

class CameraTile extends StatefulWidget {
  const CameraTile({
    super.key,
    required this.label,
    required this.streamUrl,
    this.onTap,
  });

  final String label;
  final String streamUrl;
  final VoidCallback? onTap;

  @override
  State<CameraTile> createState() => _CameraTileState();
}

class _CameraTileState extends State<CameraTile>
    with SingleTickerProviderStateMixin {
  late final AnimationController _pulse;

  @override
  void initState() {
    super.initState();
    _pulse = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1200),
    )..repeat(reverse: true);
  }

  @override
  void dispose() {
    _pulse.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: widget.onTap,
      child: Card(
        clipBehavior: Clip.antiAlias,
        child: AspectRatio(
          aspectRatio: 4 / 3,
          child: Stack(
            fit: StackFit.expand,
            children: [
              if (widget.streamUrl.startsWith('http'))
                MjpegStreamView(
                  url: widget.streamUrl,
                  fit: BoxFit.contain,
                  decodeWidth: 640,
                )
              else if (widget.streamUrl.startsWith('webrtc'))
                Container(
                  decoration: const BoxDecoration(
                    gradient: LinearGradient(
                      begin: Alignment.topCenter,
                      end: Alignment.bottomCenter,
                      colors: [Color(0xFF2A2321), Color(0xFF120E0D)],
                    ),
                  ),
                  child: Center(
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Container(
                          width: 60,
                          height: 60,
                          decoration: BoxDecoration(
                            color: Colors.white.withValues(alpha: 0.15),
                            shape: BoxShape.circle,
                            border: Border.all(
                              color: Colors.white.withValues(alpha: 0.6),
                              width: 1.5,
                            ),
                          ),
                          child: const Icon(
                            Icons.play_arrow_rounded,
                            color: Colors.white,
                            size: 36,
                          ),
                        ),
                        const SizedBox(height: 10),
                        const Text(
                          'Tap to watch live',
                          style: TextStyle(
                            color: Colors.white,
                            fontSize: 13,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ],
                    ),
                  ),
                )
              else
                Container(
                  color: ThunderColors.slate,
                  child: Center(
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(
                          Icons.videocam_outlined,
                          size: 36,
                          color: Colors.white.withValues(alpha: 0.7),
                        ),
                        const SizedBox(height: 8),
                        Text(
                          'NO VIDEO YET',
                          style: labelCaps(context, color: Colors.white70),
                        ),
                      ],
                    ),
                  ),
                ),
              Positioned(
                top: 8,
                left: 8,
                child: Row(
                  children: [
                    FadeTransition(
                      opacity: Tween(begin: 0.4, end: 1.0).animate(_pulse),
                      child: Container(
                        width: 8,
                        height: 8,
                        decoration: const BoxDecoration(
                          color: Colors.redAccent,
                          shape: BoxShape.circle,
                        ),
                      ),
                    ),
                    const SizedBox(width: 6),
                    Text(
                      widget.label,
                      style: labelCaps(context, color: Colors.white),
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
}
