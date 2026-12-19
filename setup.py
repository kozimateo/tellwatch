from setuptools import Extension, setup

setup(
    ext_modules=[
        Extension(
            "tellwatch._equity",
            sources=["src/tellwatch/_equity.c"],
            extra_compile_args=["-O3", "-std=c11"],
        )
    ]
)
