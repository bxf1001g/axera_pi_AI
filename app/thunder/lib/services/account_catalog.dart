import 'google_auth.dart';
import 'fleet_directory.dart';

/// A Thunder box saved on the signed-in account. No device code or session.
class OwnedDevice {
  const OwnedDevice({
    required this.deviceId,
    required this.operatorName,
    required this.updatedAt,
  });

  final String deviceId;
  final String operatorName;
  final DateTime updatedAt;
}

class AccountCatalogException implements Exception {
  const AccountCatalogException(this.message);
  final String message;
}

/// Reads ownership for the verified signed-in account only.
abstract class AccountCatalog {
  String? get signedInUid;
  Future<List<OwnedDevice>> loadOwned(String uid);
}

class FirestoreAccountCatalog implements AccountCatalog {
  @override
  String? get signedInUid => GoogleAuth.signedInUid;

  @override
  Future<List<OwnedDevice>> loadOwned(String uid) async {
    final signedIn = GoogleAuth.signedInUid;
    if (signedIn == null || signedIn != uid) {
      throw const AccountCatalogException(
        'This sign-in does not match the account being loaded.',
      );
    }
    final devices = await FleetDirectory.loadDevices();
    final after = GoogleAuth.signedInUid;
    if (after == null || after != uid) {
      throw const AccountCatalogException('The signed-in account changed.');
    }
    return [
      for (final device in devices)
        if (device.deviceId.isNotEmpty)
          OwnedDevice(
            deviceId: device.deviceId,
            operatorName: device.operatorName,
            updatedAt: device.updatedAt,
          ),
    ];
  }
}
