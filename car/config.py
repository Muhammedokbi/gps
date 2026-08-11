"""Arac suruculugu icin baglanti ve davranis sabitleri.

MQTT broker adresi ve topic isimleri, koprulenme kartinin gercek kodu
(ArabaGumuluKontrolKodu/KopruEsp/servo.ino) ile BIREBIR eslesmelidir;
biri degisirse digeri de guncellenmeli."""


class CarConfig:
    MAV_SERIAL = "/dev/ttyACM0"
    MAV_BAUD = 57600

    UDP_LLM_IP = "192.168.1.116"
    UDP_LLM_PORT = 5006
    # Bu porta herhangi bir UDP mesaji gelirse arac SORGUSUZ durdurulur.
    UDP_STOP_PORT = 5005

    # Dar donus icin en kritik parametre: rota uzerinde kac metre ileriye bakilacagi.
    LOOKAHEAD_M = 1.0
    # Rotanin bittigini kabul etmek icin son noktaya uzaklik esigi (metre).
    FINISH_DIST = 1.0

    # Hiz sabit: hicbir yerde yavaslama yapilmiyor.
    SPEED_FORWARD = 600

    # --- MQTT (koprulenme karti / servo.ino ile haberlesme) ---
    # servo.ino: "PC: 192.168.3.100/24, ESP32: 192.168.3.101/24"
    MQTT_BROKER_IP = "192.168.3.100"
    MQTT_BROKER_PORT = 1883

    # Komut gonderilen topic'ler (PC -> koprulenme karti -> ESP-NOW -> AnaBeyin)
    TOPIC_SURUS = "/oGaca/surus"                # "SN0500" - direksiyon/hiz
    TOPIC_DIFERANSIYEL = "/oGaca/diferansiyel"  # "1" / "0"
    TOPIC_SINYAL = "/oGaca/sinyal"              # "sol" / "sag" / "kapali"
    TOPIC_FARLAR = "/oGaca/farlar"              # "1" / "0"
    TOPIC_KOMUT = "/oGaca/komut"                # kartin kendi servolari, ör "S3,1500"
    TOPIC_YANIT = "/oGaca/yanit"                # TOPIC_KOMUT'un yaniti

    # Geri bildirim topic'leri (AnaBeyin -> ESP-NOW -> koprulenme karti -> MQTT)
    TOPIC_GB_MOD = "/oGaca/geri-bildirim/mod"                  # "otonom" / "manuel"
    TOPIC_GB_HIZ_SOL = "/oGaca/geri-bildirim/hiz-sol"
    TOPIC_GB_HIZ_SAG = "/oGaca/geri-bildirim/hiz-sag"
    TOPIC_GB_SON_KOMUT = "/oGaca/geri-bildirim/son-komut-ms"
    TOPIC_GB_DIFERANSIYEL = "/oGaca/geri-bildirim/diferansiyel"  # "acik" / "kapali"
    TOPIC_GB_SINYAL = "/oGaca/geri-bildirim/sinyal"               # "sol" / "sag" / "kapali"
    TOPIC_GB_FARLAR = "/oGaca/geri-bildirim/farlar"               # "acik" / "kapali"

    # Enkoder sayaclari (koprulenme kartinin kendi PCNT donanimi, periyodik)
    TOPIC_SOL_ENCODER = "/oGaca/sol-encoder"
    TOPIC_SAG_ENCODER = "/oGaca/sag-encoder"
