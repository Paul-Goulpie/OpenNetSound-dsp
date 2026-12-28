# Programme DSP OpenNetSound

*[English version](README.md)*

Projet SigmaStudio+ du programme du SigmaDSP ADAU1452 d'OpenNetSound, écrit de zéro
(voir l'[ADR-0007](https://github.com/Paul-Goulpie/OpenNetSound-yocto/blob/wrynose/docs/adr/0007-dsp-driver-and-firmware-fr.md)).

Le DSP se trouve entre le SAI2 du SoC et le codec PCM3168A. Le projet n'est pas modifié à la
main : `generate.py` le construit de zéro dans SigmaStudio+ par son serveur de scripting, de
sorte que toute la configuration du DSP est écrite et versionnée dans ce script. L'export du
projet est converti en source de firmware de meta-opennetsound par `ons-dspfw`
(`recipes-bsp/opennetsound-dsp-firmware`) ; la construction de l'image n'utilise que cette
source.

## Installer SigmaStudio+ sous Linux avec Wine

SigmaStudio+ est une application Windows .NET 32 bits. Elle ne démarre pas avec le
remplaçant de .NET installé par défaut par Wine (wine-mono) : l'écran de démarrage échoue
avec `XamlParseException` / `DevExpress.Xpf.Core.Internal.SvgImageSourceConverter`. Elle
fonctionne avec le .NET Framework 4.8 de Microsoft dans un préfixe Wine dédié.

Testé avec Wine 11.14 (installation 32 bits), winetricks 20260125 et SigmaStudio+ Rel 3.5.

1. Télécharger l'installeur de SigmaStudio+ (`adi_sigmastudioplus-rel3.5.0.exe`) sur le
   site d'Analog Devices (un compte est nécessaire).
2. Créer un préfixe 32 bits dédié, remplacer wine-mono par le .NET Framework 4.8 et
   installer les polices Microsoft de base :

   ```sh
   export WINEPREFIX=$HOME/.wine-sigmastudio WINEARCH=win32
   wineboot -i
   winetricks -q --force remove_mono
   winetricks -q dotnet48 corefonts
   ```

   L'installation de .NET prend une dizaine de minutes.
3. Installer SigmaStudio+ dans ce préfixe, en gardant les chemins par défaut :

   ```sh
   WINEPREFIX=$HOME/.wine-sigmastudio wine adi_sigmastudioplus-rel3.5.0.exe
   ```

4. Le lancer :

   ```sh
   WINEPREFIX=$HOME/.wine-sigmastudio wine "C:\\Analog Devices\\SigmaStudioPlus-Rel3.5\\Host\\SigmaStudioPlus.exe"
   ```

Les messages comme `err:ole:CoGetContextToken`, `AsyncCausalityTracer` ou `no Kerberos
support` dans le terminal sont sans conséquence. Les pilotes USB des boîtiers d'interface
d'Analog Devices ne fonctionnent pas sous Wine : ils ne sont pas nécessaires, le programme
n'est pas téléchargé depuis SigmaStudio+ mais exporté puis chargé par le pilote noyau.

## Générer le projet et le firmware

### Principe

- `generate.py` contient la description de la carte (horloges, ports série, broches
  multifonctions) et du programme (routage, traitement de chaque voie, contrôles), sous forme
  de données Python.
- Il pilote un SigmaStudio+ lancé par son serveur de scripting : Apache Thrift, protocole
  binaire, port TCP 9090. L'interface est décrite par `SdkScripting.Thrift`, et le client
  Python généré à partir d'elle est installé avec SigmaStudio+, dans
  `Examples/ScriptingClient/` ; `generate.py` utilise ce client, il n'est pas copié ici.
- Il ferme le projet ouvert dans SigmaStudio+ **sans l'enregistrer**, crée un nouveau projet,
  ajoute l'adaptateur USBi, la plateforme personnalisée et l'ADAU1452, règle les registres,
  construit la schématique, puis enregistre `opennetsound-ta4100.ssprj`, compile et exporte
  le projet. L'export de l'API ne compile pas de lui-même : il reprend le dernier programme
  compilé, le script compile donc d'abord (`LinkCompileConnect` ; la connexion à l'USBi
  échoue sans erreur et ne sert pas).
- Il lance `ons-dspfw import` sur l'export, avec la liste des paramètres à exposer en
  contrôles ALSA, puis vérifie les valeurs de registres de la source du firmware par rapport
  aux valeurs de la carte, et la présence de chaque contrôle. SigmaStudio+ accepte n'importe quel texte
  pour une propriété sans erreur : c'est cette vérification qui détecte un mauvais réglage.
- L'export va dans un répertoire hors de ce dépôt (un répertoire temporaire par défaut) : les
  fichiers exportés portent la mention de licence d'Analog Devices et ne sont pas publiés.
  Seules les valeurs qu'ils contiennent vont dans la source du firmware.
- La génération est reproductible : deux exécutions donnent le même fichier de projet et le
  même firmware.

### Préparer

1. Installer SigmaStudio+ avec Wine (ci-dessus).
2. Créer l'environnement Python, une fois :

   ```sh
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```

3. Cloner meta-opennetsound à côté de ce dépôt (`../meta-opennetsound`), ou donner le chemin
   de `ons-dspfw` avec `--ons-dspfw`.

### Générer

1. Lancer SigmaStudio+ (ci-dessus). Son serveur de scripting démarre avec lui.
2. Exécuter :

   ```sh
   .venv/bin/python generate.py \
       -o ../meta-opennetsound/recipes-bsp/opennetsound-dsp-firmware/files/ta4100.dspfw
   ```

   Cela prend environ 40 secondes. Sans `-o`, la source du firmware est écrite dans le
   répertoire d'export, pour essayer une modification sans toucher à meta-opennetsound.
   `--export-dir` garde l'export dans un répertoire donné, `--sigmastudio` désigne un autre
   répertoire d'installation.
3. Commiter le script et le fichier de projet ici, puis la source du firmware dans
   meta-opennetsound en citant le commit de ce dépôt dans le message.

Pour modifier le programme, modifier `generate.py`, pas le projet dans SigmaStudio+ : une
modification faite dans la fenêtre est perdue à la génération suivante. La fenêtre reste utile
pour regarder le résultat, ou pour trouver le nom et les valeurs d'une propriété
(`GetPluginProperties` de l'API, ou le fichier `.ssprj`, qui est du JSON).

Le programme peut s'essayer sur une carte sans nouvelle image : le construire avec
`ons-dspfw build ta4100.dspfw -o ta4100-dsp.bin`, le copier dans
`/lib/firmware/opennetsound/ta4100-dsp.bin` et redémarrer.

### Programme de boucle pour les mesures de latence

`--loopback` construit un programme de test où les voies de capture du SoC reçoivent ses
propres voies de lecture, par les mêmes volume, mute et vu-mètre, à la place de l'ADC ; le DAC
reçoit toujours la lecture. Il permet de mesurer la latence du chemin numérique sans câble,
avec `ons-latency` de meta-opennetsound. Le projet est enregistré dans le dossier d'export,
jamais dans ce dépôt, et le firmware ne sert qu'aux tests :

```sh
.venv/bin/python generate.py --loopback -o /tmp/ta4100-loopback.dspfw
../meta-opennetsound/recipes-bsp/opennetsound-dsp-firmware/files/ons-dspfw \
    build /tmp/ta4100-loopback.dspfw -o /tmp/ta4100-dsp.bin
```

Copier `ta4100-dsp.bin` dans `/lib/firmware/opennetsound/` sur la carte, redémarrer, lancer
`ons-latency`, puis remettre le firmware normal.

### Sécurité

Le serveur de scripting écoute sur toutes les interfaces réseau (0.0.0.0:9090) et n'a pas
d'authentification : quiconque atteint ce port peut piloter SigmaStudio+, ouvrir et écrire des
fichiers avec les droits de l'utilisateur. Bloquer le port dans le pare-feu du poste, ou ne
lancer SigmaStudio+ que lorsqu'il sert.

## Projet

- Plateforme : une plateforme personnalisée avec l'ADAU1452, piloté en SPI. L'adaptateur USBi
  de la vue système ne sert jamais : SigmaStudio+ en a seulement besoin pour lier le programme.
- Horloges : 12,288 MHz sur MCLK, PLL divisée par 4 et multipliée par 96 (réglée par le pilote
  du noyau), générateur d'horloge 1 à 48 kHz.
- Port série 0 (entrées et sorties série 0-7) : codec, horloges venant du codec. Port série 1
  (entrées et sorties série 16-23) : SAI2 du SoC, horloges venant du DSP. Les deux en TDM de
  8 voies de 32 bits, left justified, mots de 24 bits. Les ports 2 et 3, inutilisés, sont
  esclaves d'horloge.
- MP6 à MP9, MP12 et MP13 : sorties vers le SoC.
- Programme : les 8 voies du SoC vont vers les voies du DAC (« Playback 1 » à « Playback 8 »)
  et les 8 voies de l'ADC vers les voies du SoC (« Capture 1 » à « Capture 8 »). Chaque voie
  passe par un volume et un mute, tous deux avec une rampe (RC slew) pour éviter les clics ;
  un vu-mètre crête (enveloppe crête, retombée par défaut) suit le volume, avant le mute, de
  sorte qu'une voie coupée montre encore son signal.

## Contrôles

Le pilote du noyau expose les paramètres du programme en contrôles ALSA de la carte son.
Chacun est un contrôle d'octets qui contient un mot en virgule fixe 8.24, big endian
(`0x01000000` = 1,0) :

| Contrôle | Valeur |
|----------|--------|
| `Playback N Volume`, `Capture N Volume` | gain linéaire, de 0 à `0x01000000` (0 dB, le maximum) |
| `Playback N Switch`, `Capture N Switch` | `0x01000000` : son actif, `0` : coupé |
| `ReadBack Playback N Peak`, `ReadBack Capture N Peak` | niveau crête, `0x01000000` = 0 dBFS ; relu dans le DSP à chaque lecture |

En dB : `20 * log10(valeur / 0x01000000)`. Exemples avec `amixer` :

```sh
amixer -c0 controls | grep Playback
amixer -c0 cset name='Playback 1 Volume' 0x00,0x80,0x00,0x00    # -6 dB
amixer -c0 cset name='Playback 1 Switch' 0x00,0x00,0x00,0x00    # mute
amixer -c0 cget name='ReadBack Playback 1 Peak'
```

Testé sur la TA4100 : un sinus à 1 kHz à -20 dBFS sur la voie 1 se lit `0x001997ea`
(-20,0 dBFS) à 0 dB et `0x000ccbad` (-26,0 dBFS) à -6 dB ; un volume à 0 ou un switch coupé
donne une voie de capture silencieuse.

Limites :

- Les vu-mètres de capture fonctionnent sans flux de capture : le pilote garde l'ADC et la
  liaison codec vers DSP alimentés. Les vu-mètres de lecture montrent le signal du SoC, donc
  rien sans flux de lecture ; le côté DAC n'est alimenté que pendant la lecture.
- Les valeurs sont écrites telles quelles, sans le safeload du DSP : sans problème pour un
  contrôle d'un mot, comme ici.
- Les valeurs de volume et de crête sont des mots bruts, la conversion en dB est laissée à
  l'application (API d'OpenNetSound).

## Licence

MIT, voir [COPYING.MIT](COPYING.MIT).
