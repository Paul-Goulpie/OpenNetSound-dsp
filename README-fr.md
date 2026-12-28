# Programme DSP OpenNetSound

*[English version](README.md)*

Projet SigmaStudio+ du programme du SigmaDSP ADAU1452 d'OpenNetSound, écrit de zéro
(voir l'[ADR-0007](https://github.com/Paul-Goulpie/OpenNetSound-yocto/blob/wrynose/docs/adr/0007-dsp-driver-and-firmware-fr.md)).

Le DSP est placé entre le SAI2 du SoC et le codec PCM3168A. Le projet ne sert qu'à modifier
le programme du DSP : son export est converti en fichier firmware par `ons-dspfw`
(meta-opennetsound, `recipes-bsp/opennetsound-dsp-firmware`), et le build n'utilise que les
fichiers exportés.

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

## Mettre à jour le firmware

1. Modifier le programme dans SigmaStudio+, enregistrer le projet et le compiler
   (Action > Link Compile, Maj+F7).
2. Exporter la séquence de chargement : Action > Export System Files, dans un répertoire hors
   de ce dépôt. Les fichiers exportés portent la mention de licence d'Analog Devices et ne
   sont pas publiés : seules les valeurs qu'ils contiennent vont dans la source du firmware.
3. Écrire la source du firmware dans meta-opennetsound :

   ```sh
   ons-dspfw import <répertoire d'export>/opennetsound-ta4100_ADAU145xSchematic_0_TxBuffer.dat \
       -o meta-opennetsound/recipes-bsp/opennetsound-dsp-firmware/files/ta4100.dspfw
   ```

   `ons-dspfw` est dans `recipes-bsp/opennetsound-dsp-firmware/files/`. L'import écarte les
   registres que le pilote du noyau règle lui-même (reset logiciel, hibernation, PLL, CLKOUT).
4. Commiter le projet ici, puis la source du firmware dans meta-opennetsound en citant le
   commit du projet dans le message.

Le programme peut s'essayer sur une carte sans nouvelle image : le construire avec
`ons-dspfw build ta4100.dspfw -o ta4100-dsp.bin`, le copier dans
`/lib/firmware/opennetsound/ta4100-dsp.bin` et redémarrer.

## Projet

- Plateforme : une plateforme personnalisée avec l'ADAU1452, piloté en SPI. L'adaptateur USBi
  de la vue système ne sert jamais : SigmaStudio+ en a seulement besoin pour lier le programme.
- Horloges : 12,288 MHz sur MCLK, PLL divisée par 4 et multipliée par 96, CLKOUT à 256 fs,
  générateur d'horloge 1 à 48 kHz.
- Port série 0 (entrées et sorties série 0-7) : codec, horloges venant du codec. Port série 1
  (entrées et sorties série 16-23) : SAI2 du SoC, horloges venant du DSP. Les deux en TDM de
  8 voies de 32 bits, left justified, mots de 24 bits.
- MP6 à MP9, MP12 et MP13 : sorties vers le SoC.
- Programme : passage direct, voies du SoC vers le DAC et voies de l'ADC vers le SoC.

## Licence

MIT, voir [COPYING.MIT](COPYING.MIT).
