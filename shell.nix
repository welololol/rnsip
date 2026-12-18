let
  pkgs = import <nixpkgs> { };

  python = pkgs.python3.override {
    self = python;
    packageOverrides = pyfinal: pyprev: {
      rnsip = pyfinal.callPackage ./default.nix { inherit pkgs; };
    };
  };

in
pkgs.mkShell {
  packages = [
    (python.withPackages (python-pkgs: [
      # select Python packages here
      python-pkgs.rnsip
    ]))
  ];
}
